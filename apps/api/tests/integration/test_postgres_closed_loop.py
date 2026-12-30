"""Real PostgreSQL 16 integration tests against jiumai_test database."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

import app.db.models  # noqa: F401
from app.core.config import EnvSettings
from app.db.base import Base
from app.db.enums import ErrorCategory, ReportStatus, RunStatus, StepName
from app.db.session import create_engine_and_sessionmaker
from app.engine.runner import Runner
from app.engine.store import PostgresRunRepository
from app.main import create_app
from app.services.portal_store import PostgresPortalStore
from tests.fakes import FakeLLMClient, FakeSearcher, build_fake_html_fetcher

TEST_DB_URL = os.getenv(
    "JIUMAI_TEST_DATABASE_URL",
    "postgresql+asyncpg://jiumai:jiumai_dev@localhost:55433/jiumai_test",
)
ADMIN_PWD = "pg-integration-admin-pass-2026"
SESSION_SECRET = "p" * 40


async def _reset_test_schema() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_closed_loop_resume_and_public_isolation(tmp_path: Path) -> None:
    await _reset_test_schema()

    env = EnvSettings(
        _env_file=None,
        database_url=TEST_DB_URL,
        artifact_dir=tmp_path / "artifacts",
        admin_password=ADMIN_PWD,
        admin_session_secret=SESSION_SECRET,
    )
    engine, sf = create_engine_and_sessionmaker(env)
    searcher = FakeSearcher(fail_keywords={"COMPETITOR"})
    llm = FakeLLMClient()
    runner = Runner(
        repo=PostgresRunRepository(sf),
        searcher=searcher,
        llm=llm,
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    store = PostgresPortalStore(sf)
    app = create_app(env, portal_store=store, runner=runner)

    try:
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            login = await client.post("/api/admin/auth/login", json={"password": ADMIN_PWD})
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['token']}"}

            # 1. Trigger monthly run -> COMPETITOR fails -> persisted in real PostgreSQL
            resp = await client.post(
                "/api/admin/runs/monthly",
                json={"month": "2026-11", "wait": True},
                headers=headers,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["created"] is True
            run_id = data["run"]["id"]
            assert data["run"]["status"] == RunStatus.FAILED.value
            comp = next(
                s for s in data["run"]["steps"] if s["step_name"] == StepName.COMPETITOR.value
            )
            assert comp["error_category"] == ErrorCategory.SEARCH_EMPTY.value

            # Idempotency check in PostgreSQL
            dup = await client.post(
                "/api/admin/runs/monthly",
                json={"month": "2026-11", "wait": True},
                headers=headers,
            )
            assert dup.status_code == 200
            assert dup.json()["created"] is False
            assert dup.json()["run"]["id"] == run_id

            # 2. Resume in real PostgreSQL -> skips already succeeded steps
            searcher.fail_keywords.clear()
            resumed = await client.post(
                f"/api/admin/runs/{run_id}/resume?wait=true", headers=headers
            )
            assert resumed.status_code == 200
            resumed_run = resumed.json()
            assert resumed_run["status"] == RunStatus.READY_FOR_REVIEW.value
            report_id = resumed_run["report_id"]
            assert report_id is not None

            attempts = {s["step_name"]: s["attempt"] for s in resumed_run["steps"]}
            assert attempts[StepName.PLAN.value] == 1
            assert attempts[StepName.POLITICS.value] == 1
            assert attempts[StepName.COMPETITOR.value] == 2

            # 3. Draft is hidden from public portal
            assert (await client.get("/api/public/reports")).json() == []
            assert (await client.get("/api/public/reports/monthly-2026-11")).status_code == 404

            # 4. Edit draft with row lock + reject + publish + republish overwrite
            bad_ver = await client.put(
                f"/api/admin/reports/{report_id}/draft",
                json={"markdown": "# stale", "expected_version": 99},
                headers=headers,
            )
            assert bad_ver.status_code == 409

            edit1 = await client.put(
                f"/api/admin/reports/{report_id}/draft",
                json={"markdown": "# PG真实发布版 v1", "expected_version": 1},
                headers=headers,
            )
            assert edit1.status_code == 200
            assert edit1.json()["draft_version"] == 2

            rej = await client.post(
                f"/api/admin/reports/{report_id}/reject",
                json={"note": "复核一次", "expected_version": 2},
                headers=headers,
            )
            assert rej.status_code == 200
            assert rej.json()["status"] == ReportStatus.REJECTED.value

            pub1 = await client.post(
                f"/api/admin/reports/{report_id}/publish",
                json={"expected_version": 2},
                headers=headers,
            )
            assert pub1.status_code == 200
            assert pub1.json()["published_version"] == 1

            # Public route now returns published markdown with zero internal fields
            pub_detail = (await client.get("/api/public/reports/monthly-2026-11")).json()
            assert pub_detail["markdown"] == "# PG真实发布版 v1"
            assert len(pub_detail["sources"]) == 5
            assert "snapshot_sha" not in pub_detail
            assert "draft_markdown" not in pub_detail

            # Verify audit logs actually persisted in PostgreSQL
            async with sf() as session:
                cnt = (await session.execute(text("SELECT count(*) FROM audit_logs"))).scalar_one()
                assert cnt == 3
    finally:
        await engine.dispose()
