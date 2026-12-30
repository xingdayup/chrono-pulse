"""Unit tests for Step 6: settings API, APScheduler hot reschedule, artifacts, and recovery."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.core.config import EnvSettings
from app.db.enums import ErrorCategory, RunStatus, StepName, StepStatus
from app.engine.runner import Runner
from app.engine.store import StoredEvidence
from app.main import create_app
from app.scheduler import previous_month_str
from app.storage.artifact_store import ArtifactStore
from tests.fakes import (
    FakeLLMClient,
    FakeSearcher,
    InMemoryPortalStore,
    InMemoryRunRepository,
    build_fake_html_fetcher,
)

ADMIN_PWD = "jiumai-settings-test-password-2026"
SESSION_SECRET = "s" * 40


def _make_client(tmp_path: Path) -> tuple[TestClient, InMemoryRunRepository, ArtifactStore]:
    repo = InMemoryRunRepository()
    store = InMemoryPortalStore(repo)
    art_store = ArtifactStore(tmp_path / "artifacts")
    runner = Runner(
        repo=repo,
        searcher=FakeSearcher(),
        llm=FakeLLMClient(),
        fetcher=build_fake_html_fetcher(),
        artifact_store=art_store,
        retry_base_delay_s=0.0,
    )
    env = EnvSettings(
        _env_file=None,
        artifact_dir=tmp_path / "artifacts",
        admin_password=ADMIN_PWD,
        admin_session_secret=SESSION_SECRET,
        deepseek_api_key="sk-secret-never-leak",
        tavily_api_key="tvly-secret-never-leak",
        feishu_reviewer_open_id="ou_reviewer_secret",
    )
    app = create_app(env, portal_store=store, runner=runner, enable_scheduler=True)
    return TestClient(app), repo, art_store


def _auth_headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/admin/auth/login", json={"password": ADMIN_PWD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_previous_month_str_handles_year_rollover() -> None:
    jan1 = datetime(2027, 1, 1, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert previous_month_str("Asia/Shanghai", jan1) == "2026-12"
    dec1 = datetime(2026, 12, 1, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert previous_month_str("Asia/Shanghai", dec1) == "2026-11"


def test_settings_optimistic_lock_secret_masking_and_hot_reschedule(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    with client:
        # Anonymous blocked
        assert client.get("/api/admin/settings").status_code == 401
        assert client.get("/api/admin/auth/me").status_code == 401

        headers = _auth_headers(client)
        me = client.get("/api/admin/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["authenticated"] is True

        # GET returns effective config, versions=0, scheduler running, and ZERO raw secrets
        r = client.get("/api/admin/settings", headers=headers)
        assert r.status_code == 200
        raw_text = r.text
        assert "sk-secret-never-leak" not in raw_text
        assert "tvly-secret-never-leak" not in raw_text
        assert "ou_reviewer_secret" not in raw_text
        assert ADMIN_PWD not in raw_text

        data = r.json()
        assert data["versions"]["schedule"] == 0
        assert data["secrets_status"]["deepseek_api_key_configured"] is True
        assert data["readonly_env"]["feishu_reviewer_configured"] is True
        assert data["scheduler"]["running"] is True
        assert data["scheduler"]["next_run_time"] is not None

        # Unknown field (or attempt to inject secret) rejected with 422
        bad_field = client.put(
            "/api/admin/settings/llm",
            json={
                "value": {
                    "text_model": "deepseek-v4-pro",
                    "deepseek_api_key": "injected",
                },
                "expected_version": 0,
            },
            headers=headers,
        )
        assert bad_field.status_code == 422

        # Unknown section rejected with 404
        assert (
            client.put(
                "/api/admin/settings/secrets",
                json={"value": {}, "expected_version": 0},
                headers=headers,
            ).status_code
            == 404
        )

        # Invalid cron rejected with 422
        bad_cron = client.put(
            "/api/admin/settings/schedule",
            json={
                "value": {"enabled": True, "cron": "not a cron", "timezone": "Asia/Shanghai"},
                "expected_version": 0,
            },
            headers=headers,
        )
        assert bad_cron.status_code == 422

        # Stale version rejected with 409
        stale = client.put(
            "/api/admin/settings/schedule",
            json={
                "value": {"enabled": True, "cron": "30 10 2 * *", "timezone": "Asia/Shanghai"},
                "expected_version": 5,
            },
            headers=headers,
        )
        assert stale.status_code == 409

        # Valid update hot-reschedules APScheduler immediately
        upd = client.put(
            "/api/admin/settings/schedule",
            json={
                "value": {"enabled": True, "cron": "30 10 2 * *", "timezone": "Asia/Shanghai"},
                "expected_version": 0,
            },
            headers=headers,
        )
        assert upd.status_code == 200
        upd_data = upd.json()
        assert upd_data["versions"]["schedule"] == 1
        assert upd_data["scheduler"]["cron"] == "30 10 2 * *"
        assert upd_data["scheduler"]["next_run_time"] is not None

        # Disabling schedule removes next_run_time immediately
        dis = client.put(
            "/api/admin/settings/schedule",
            json={
                "value": {"enabled": False, "cron": "30 10 2 * *", "timezone": "Asia/Shanghai"},
                "expected_version": 1,
            },
            headers=headers,
        )
        assert dis.status_code == 200
        assert dis.json()["versions"]["schedule"] == 2
        assert dis.json()["scheduler"]["enabled"] is False
        assert dis.json()["scheduler"]["next_run_time"] is None


def test_admin_artifacts_requires_auth_and_db_registration(tmp_path: Path) -> None:
    client, repo, art_store = _make_client(tmp_path)
    png_bytes = b"\x89PNG\r\n\x1a\nfake-chart-payload"
    registered_ref = art_store.put(png_bytes, "png")
    unregistered_ref = art_store.put(b"unregistered-secret-file", "txt")

    # Register ONLY `registered_ref` on an evidence row
    repo.evidences[1] = [
        StoredEvidence(
            id=1,
            perspective="MARKET",
            step_name="MARKET",
            source_type="PDF",
            url="https://pdf.dfcfw.com/sample.pdf",
            publisher="东方财富研报",
            title="样例图表",
            published_at=None,
            date_unknown=True,
            source_location="p.3",
            quoted_text="图表摘录",
            snapshot_sha=None,
            figure_sha=registered_ref.sha256,
        )
    ]

    with client:
        # Anonymous blocked
        assert client.get(f"/api/admin/artifacts/{registered_ref.sha256}").status_code == 401

        headers = _auth_headers(client)
        # Path traversal / invalid SHA rejected
        assert client.get("/api/admin/artifacts/not-a-sha", headers=headers).status_code == 404
        # Unregistered artifact on disk MUST NOT be served
        unreg = client.get(f"/api/admin/artifacts/{unregistered_ref.sha256}", headers=headers)
        assert unreg.status_code == 404
        # Registered artifact returns exact bytes with image/png & private Cache-Control
        ok = client.get(f"/api/admin/artifacts/{registered_ref.sha256}", headers=headers)
        assert ok.status_code == 200
        assert ok.content == png_bytes
        assert ok.headers["content-type"] == "image/png"
        assert "private" in ok.headers["cache-control"]


def test_startup_recovery_marks_zombie_running_run_interrupted(tmp_path: Path) -> None:
    repo = InMemoryRunRepository()
    store = InMemoryPortalStore(repo)
    rec, _ = repo.create_run(
        run_type="MONTHLY",
        slug="monthly-2026-10",
        topic="zombie run",
        question="test",
        window_start=datetime(2026, 10, 1).date(),
        window_end=datetime(2026, 10, 31).date(),
        idempotency_key="monthly-2026-10",
        config_snapshot={},
    )
    rec.status = RunStatus.RUNNING.value
    # Seed a RUNNING step
    import asyncio

    asyncio.run(repo.ensure_steps(rec.id))
    repo.steps[rec.id][StepName.MARKET.value].status = StepStatus.RUNNING.value

    runner = Runner(
        repo=repo,
        searcher=FakeSearcher(),
        llm=FakeLLMClient(),
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    env = EnvSettings(
        _env_file=None,
        artifact_dir=tmp_path / "artifacts",
        admin_password=ADMIN_PWD,
        admin_session_secret=SESSION_SECRET,
    )
    app = create_app(env, portal_store=store, runner=runner, enable_scheduler=False)

    with TestClient(app):
        assert repo.runs[rec.id].status == RunStatus.FAILED.value
        st = repo.steps[rec.id][StepName.MARKET.value]
        assert st.status == StepStatus.FAILED.value
        assert st.error_category == ErrorCategory.INTERRUPTED.value
