"""Real PG 16 integration test for cross-month Wiki, Memory-Aware PLAN, and overwrite sync."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import TypeVar

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import create_async_engine

import app.db.models  # noqa: F401
from app.core.config import EnvSettings
from app.db.base import Base
from app.db.enums import ClaimStatus, EntityKind, WikiSyncStatus
from app.db.session import create_engine_and_sessionmaker
from app.engine.runner import Runner
from app.engine.store import PostgresRunRepository
from app.llm.usage import Usage, estimate_cost_usd
from app.main import create_app
from app.schemas.llm_io import (
    ClaimLintRelation,
    EntityLintOutput,
    ExtractedWikiClaim,
    PlanOutput,
    WikiCompileOutput,
)
from app.services.portal_store import PostgresPortalStore
from app.wiki.service import WikiService
from app.wiki.store import PostgresWikiRepository
from tests.fakes import FakeLLMClient, FakeSearcher, build_fake_html_fetcher

TEST_DB_URL = os.getenv(
    "JIUMAI_TEST_DATABASE_URL",
    "postgresql+asyncpg://jiumai:jiumai_dev@localhost:55433/jiumai_test",
)
ADMIN_PWD = "pg-wiki-integration-pass-2026"
SESSION_SECRET = "w" * 40
T = TypeVar("T", bound=BaseModel)


class _CrossMonthLLM(FakeLLMClient):
    def __init__(self) -> None:
        super().__init__()
        self.plan_prompts: list[str] = []
        self._compile_call = 0

    async def complete_json(
        self, model: str, messages: list[dict[str, str]], schema: type[T]
    ) -> tuple[T, Usage]:
        usage = Usage(model, 200, 100, 10, estimate_cost_usd(model, 200, 100))
        if schema is PlanOutput:
            self.plan_prompts.append(messages[-1]["content"])
            return await super().complete_json(model, messages, schema)

        if schema is WikiCompileOutput:
            self._compile_call += 1
            if self._compile_call == 1:
                out = WikiCompileOutput(
                    claims=[
                        ExtractedWikiClaim(
                            existing_entity_id=None,
                            entity_kind=EntityKind.POLICY,
                            canonical_name="人工智能医疗器械注册审查指导原则",
                            aliases=["AI医疗器械指导原则"],
                            entity_summary="药监局AI医疗器械审评规范",
                            perspective="POLITICS",
                            claim_text="药监局发布2026修订版征求意见稿",
                            valid_from=date(2026, 10, 10),
                            status="DRAFT_OPINION",
                            ref_numbers=[1],
                        )
                    ]
                )
            elif self._compile_call == 2:
                out = WikiCompileOutput(
                    claims=[
                        ExtractedWikiClaim(
                            existing_entity_id=1,
                            entity_kind=EntityKind.POLICY,
                            canonical_name="人工智能医疗器械注册审查指导原则",
                            aliases=[],
                            entity_summary="药监局AI医疗器械审评规范（已生效）",
                            perspective="POLITICS",
                            claim_text="药监局正式印发2026版指导原则",
                            valid_from=date(2026, 11, 15),
                            status="ACTIVE",
                            ref_numbers=[1],
                        )
                    ]
                )
            else:
                out = WikiCompileOutput(
                    claims=[
                        ExtractedWikiClaim(
                            existing_entity_id=1,
                            entity_kind=EntityKind.POLICY,
                            canonical_name="人工智能医疗器械注册审查指导原则",
                            aliases=[],
                            entity_summary="药监局AI医疗器械审评规范（订正版）",
                            perspective="POLITICS",
                            claim_text="药监局正式印发2026版指导原则（含大模型补充说明）",
                            valid_from=date(2026, 11, 15),
                            status="ACTIVE",
                            ref_numbers=[1],
                        )
                    ]
                )
            return out, usage  # type: ignore[return-value]

        if schema is EntityLintOutput:
            out = EntityLintOutput(
                relations=[
                    ClaimLintRelation(
                        new_claim_index=0,
                        existing_claim_id=1,
                        relation="POLICY_UPDATE",
                        summary="由征求意见稿正式印发",
                    )
                ]
            )
            return out, usage  # type: ignore[return-value]

        return await super().complete_json(model, messages, schema)


async def _reset_test_schema() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_cross_month_wiki_memory_and_overwrite_sync(tmp_path: Path) -> None:
    await _reset_test_schema()
    env = EnvSettings(
        _env_file=None,
        database_url=TEST_DB_URL,
        artifact_dir=tmp_path / "artifacts",
        admin_password=ADMIN_PWD,
        admin_session_secret=SESSION_SECRET,
    )
    engine, sf = create_engine_and_sessionmaker(env)
    llm = _CrossMonthLLM()
    wiki_svc = WikiService(repo=PostgresWikiRepository(sf), llm=llm)

    # Serve 2026-10 dates first, then swap to 2026-11 dates for Month 2
    month_dates = {"current": "2026年10月15日"}

    async def _dynamic_fetcher(url: str):
        return await build_fake_html_fetcher(date_overrides={url: month_dates["current"]})(url)

    oct_urls = {
        "POLITICS": ("https://www.nhsa.gov.cn/art/policy_oct.html", "医保AI十月政策"),
        "MARKET": ("https://vcbeat.top/news/market_oct.html", "十月行情"),
        "COMPETITOR": ("https://static.cninfo.com.cn/comp_oct.html", "十月竞品"),
        "CUSTOMER": ("https://www.ccgp.gov.cn/bid_oct.html", "十月采购"),
        "COMPANY": ("https://www.999.com.cn/news/cr999_oct.html", "十月三九"),
    }
    searcher = FakeSearcher(url_overrides=oct_urls)
    runner = Runner(
        repo=PostgresRunRepository(sf),
        searcher=searcher,
        llm=llm,
        wiki_service=wiki_svc,
        fetcher=_dynamic_fetcher,
        retry_base_delay_s=0.0,
    )
    app = create_app(
        env,
        portal_store=PostgresPortalStore(sf),
        runner=runner,
        wiki_service=wiki_svc,
    )

    try:
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        ):
            login = await client.post("/api/admin/auth/login", json={"password": ADMIN_PWD})
            headers = {"Authorization": f"Bearer {login.json()['token']}"}

            # 1. Run & publish Month 1 (2026-10) -> Wiki compiles DRAFT_OPINION claim
            m1 = await client.post(
                "/api/admin/runs/monthly",
                json={"month": "2026-10", "wait": True},
                headers=headers,
            )
            assert m1.status_code == 200, m1.text
            assert m1.json()["run"]["status"] == "READY_FOR_REVIEW", m1.json()
            rep1_id = m1.json()["run"]["report_id"]
            assert (await client.get("/api/public/timeline")).json() == []

            pub1 = await client.post(
                f"/api/admin/reports/{rep1_id}/publish?wait_wiki=true",
                json={"expected_version": 1},
                headers=headers,
            )
            assert pub1.status_code == 200
            assert pub1.json()["wiki_sync_status"] == WikiSyncStatus.SUCCESS.value

            tl1 = (await client.get("/api/public/timeline?kind=POLICY")).json()
            assert len(tl1) == 1
            assert tl1[0]["claims"][0]["status"] == ClaimStatus.DRAFT_OPINION.value

            # 2. Run Month 2 (2026-11) -> verify Memory-Aware PLAN received Month 1 Wiki memory!
            month_dates["current"] = "2026年11月15日"
            searcher.url_overrides = {}
            m2 = await client.post(
                "/api/admin/runs/monthly",
                json={"month": "2026-11", "wait": True},
                headers=headers,
            )
            rep2_id = m2.json()["run"]["report_id"]
            assert len(llm.plan_prompts) == 2
            assert "人工智能医疗器械注册审查指导原则" in llm.plan_prompts[1]
            assert "DRAFT_OPINION" in llm.plan_prompts[1]

            # 3. Publish Month 2 -> supersedes Month 1 DRAFT_OPINION in real PostgreSQL!
            pub2 = await client.post(
                f"/api/admin/reports/{rep2_id}/publish?wait_wiki=true",
                json={"expected_version": 1},
                headers=headers,
            )
            assert pub2.status_code == 200
            assert pub2.json()["wiki_sync_status"] == WikiSyncStatus.SUCCESS.value

            tl2 = (await client.get("/api/public/timeline?kind=POLICY")).json()
            assert len(tl2) == 1
            statuses = {c["source_slug"]: c["status"] for c in tl2[0]["claims"]}
            assert statuses["monthly-2026-10"] == ClaimStatus.SUPERSEDED.value
            assert statuses["monthly-2026-11"] == ClaimStatus.ACTIVE.value
            assert len(tl2[0]["conflicts"]) == 1
            assert tl2[0]["conflicts"][0]["conflict_type"] == "POLICY_UPDATE"

            # 4. Overwrite republish Month 2 -> Wiki rolls back v1 delta & syncs v2 cleanly
            edit2 = await client.put(
                f"/api/admin/reports/{rep2_id}/draft",
                json={
                    "markdown": "# 订正版 2026-11\n\n正式印发含大模型补充说明 [1]",
                    "expected_version": 1,
                },
                headers=headers,
            )
            assert edit2.json()["draft_version"] == 2
            pub2_v2 = await client.post(
                f"/api/admin/reports/{rep2_id}/publish?wait_wiki=true",
                json={"expected_version": 2},
                headers=headers,
            )
            assert pub2_v2.status_code == 200
            assert pub2_v2.json()["published_version"] == 2
            assert pub2_v2.json()["wiki_sync_status"] == WikiSyncStatus.SUCCESS.value

            tl3 = (await client.get("/api/public/timeline?kind=POLICY")).json()
            assert len(tl3[0]["claims"]) == 2  # still exactly 2 claims (no duplicates!)
            m2_claim = next(c for c in tl3[0]["claims"] if c["source_slug"] == "monthly-2026-11")
            assert "大模型补充说明" in m2_claim["claim_text"]

            # 5. Public report detail exposes cross-month `changes` without leaking internal data
            rep2_pub = (await client.get("/api/public/reports/monthly-2026-11")).json()
            assert len(rep2_pub["changes"]) == 1
            assert rep2_pub["changes"][0]["conflict_type"] == "POLICY_UPDATE"

            # 6. Settings CRUD persists in real PostgreSQL app_settings with optimistic locking
            cfg0 = (await client.get("/api/admin/settings", headers=headers)).json()
            assert cfg0["versions"]["schedule"] == 0
            cfg1 = await client.put(
                "/api/admin/settings/schedule",
                json={
                    "value": {"enabled": True, "cron": "15 8 1 * *", "timezone": "Asia/Shanghai"},
                    "expected_version": 0,
                },
                headers=headers,
            )
            assert cfg1.status_code == 200
            assert cfg1.json()["versions"]["schedule"] == 1
            assert cfg1.json()["config"]["schedule"]["cron"] == "15 8 1 * *"

            # 7. Admin conflict listing & manual resolution works on real PostgreSQL
            cfs = (await client.get("/api/admin/conflicts", headers=headers)).json()
            assert len(cfs) == 1
            cf_id = cfs[0]["id"]
            res_cf = await client.post(
                f"/api/admin/conflicts/{cf_id}/resolve",
                json={"resolution": "keep_both", "note": "人工确认两条并行留档"},
                headers=headers,
            )
            assert res_cf.status_code == 200
            res_data = res_cf.json()
            assert res_data["resolved"] is True
            assert res_data["claim_a"]["status"] == ClaimStatus.ACTIVE.value
            assert res_data["claim_b"]["status"] == ClaimStatus.ACTIVE.value
            assert "人工确认两条并行留档" in res_data["summary"]
    finally:
        await engine.dispose()
