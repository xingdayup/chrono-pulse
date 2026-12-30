"""Closed-loop HTTP API tests for Step 4: auth, run, resume, review, public isolation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import EnvSettings
from app.db.enums import ErrorCategory, ReportStatus, RunStatus, StepName
from app.engine.runner import Runner
from app.main import create_app
from tests.fakes import (
    FakeLLMClient,
    FakeSearcher,
    InMemoryPortalStore,
    InMemoryRunRepository,
    build_fake_html_fetcher,
)

ADMIN_PWD = "jiumai-test-admin-password-2026"
SESSION_SECRET = "s" * 40


def _build_test_client(
    tmp_path: Path,
    *,
    searcher: FakeSearcher | None = None,
    llm: FakeLLMClient | None = None,
) -> tuple[TestClient, InMemoryRunRepository, FakeSearcher]:
    repo = InMemoryRunRepository()
    store = InMemoryPortalStore(repo)
    fake_search = searcher or FakeSearcher()
    fake_llm = llm or FakeLLMClient()
    runner = Runner(
        repo=repo,
        searcher=fake_search,
        llm=fake_llm,
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    env = EnvSettings(
        _env_file=None,
        artifact_dir=tmp_path / "artifacts",
        admin_password=ADMIN_PWD,
        admin_session_secret=SESSION_SECRET,
    )
    app = create_app(env, portal_store=store, runner=runner)
    return TestClient(app), repo, fake_search


def _auth_headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/admin/auth/login", json={"password": ADMIN_PWD})
    assert resp.status_code == 200
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_full_http_closed_loop_and_public_private_boundary(tmp_path: Path) -> None:
    client, repo, _ = _build_test_client(tmp_path)
    with client:
        # 1. Admin routes strictly reject anonymous requests
        assert client.get("/api/admin/runs").status_code == 401
        assert client.get("/api/admin/reports/1").status_code == 401
        assert client.post("/api/admin/auth/login", json={"password": "wrong"}).status_code == 401

        headers = _auth_headers(client)

        # 2. Trigger monthly run (idempotent on second call)
        r1 = client.post(
            "/api/admin/runs/monthly",
            json={"month": "2026-11", "wait": True},
            headers=headers,
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["created"] is True
        assert body1["run"]["status"] == RunStatus.READY_FOR_REVIEW.value
        report_id = body1["run"]["report_id"]
        assert report_id is not None

        r_dup = client.post(
            "/api/admin/runs/monthly",
            json={"month": "2026-11", "wait": True},
            headers=headers,
        )
        assert r_dup.status_code == 200
        assert r_dup.json()["created"] is False
        assert r_dup.json()["run"]["id"] == body1["run"]["id"]

        # 3. Hard public boundary: READY_FOR_REVIEW draft must NOT be visible anonymously
        assert client.get("/api/public/reports").json() == []
        assert client.get("/api/public/reports/monthly-2026-11").status_code == 404

        # 4. Admin draft editing with optimistic lock
        rep_resp = client.get(f"/api/admin/reports/{report_id}", headers=headers)
        assert rep_resp.status_code == 200
        rep = rep_resp.json()
        assert rep["draft_version"] == 1
        assert len(rep["evidences"]) == 5

        stale = client.put(
            f"/api/admin/reports/{report_id}/draft",
            json={"markdown": "# stale", "expected_version": 99},
            headers=headers,
        )
        assert stale.status_code == 409

        edited = client.put(
            f"/api/admin/reports/{report_id}/draft",
            json={"markdown": "# 审校后正文 v1\n\n已核对五情证据。", "expected_version": 1},
            headers=headers,
        )
        assert edited.status_code == 200
        assert edited.json()["draft_version"] == 2

        # 5. Reject -> still invisible publicly -> allow editing & publishing from REJECTED
        rej = client.post(
            f"/api/admin/reports/{report_id}/reject",
            json={"note": "先补充一段说明", "expected_version": 2},
            headers=headers,
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == ReportStatus.REJECTED.value
        assert client.get("/api/public/reports/monthly-2026-11").status_code == 404

        pub1 = client.post(
            f"/api/admin/reports/{report_id}/publish",
            json={"expected_version": 2},
            headers=headers,
        )
        assert pub1.status_code == 200
        assert pub1.json()["status"] == ReportStatus.PUBLISHED.value
        assert pub1.json()["published_version"] == 1

        # 6. Public portal now sees ONLY published markdown & safe source metadata
        pub_list = client.get("/api/public/reports").json()
        assert len(pub_list) == 1
        assert pub_list[0]["slug"] == "monthly-2026-11"

        pub_detail = client.get("/api/public/reports/monthly-2026-11").json()
        assert pub_detail["markdown"] == "# 审校后正文 v1\n\n已核对五情证据。"
        assert pub_detail["published_version"] == 1
        assert len(pub_detail["sources"]) == 5
        for forbidden_key in ("draft_markdown", "snapshot_sha", "figure_sha", "steps", "findings"):
            assert forbidden_key not in pub_detail
        for src in pub_detail["sources"]:
            assert "snapshot_sha" not in src
            assert "figure_sha" not in src

        # 7. Overwrite publish from PUBLISHED (per confirmed lifecycle rule)
        edited2 = client.put(
            f"/api/admin/reports/{report_id}/draft",
            json={"markdown": "# 审校订正版 v2\n\n已更新口径。", "expected_version": 2},
            headers=headers,
        )
        assert edited2.json()["draft_version"] == 3
        # Public still serves v1 until explicitly republished
        assert (
            client.get("/api/public/reports/monthly-2026-11")
            .json()["markdown"]
            .startswith("# 审校后正文 v1")
        )

        pub2 = client.post(
            f"/api/admin/reports/{report_id}/publish",
            json={"expected_version": 3},
            headers=headers,
        )
        assert pub2.status_code == 200
        assert pub2.json()["published_version"] == 2
        assert (
            client.get("/api/public/reports/monthly-2026-11")
            .json()["markdown"]
            .startswith("# 审校订正版 v2")
        )
        assert len(repo.audit_logs) >= 4


def test_http_failure_attribution_and_resume_endpoint(tmp_path: Path) -> None:
    searcher = FakeSearcher(fail_keywords={"COMPETITOR"})
    client, _, _ = _build_test_client(tmp_path, searcher=searcher)
    with client:
        headers = _auth_headers(client)
        r = client.post(
            "/api/admin/runs/monthly",
            json={"month": "2026-11", "wait": True},
            headers=headers,
        )
        assert r.status_code == 200
        run_data = r.json()["run"]
        run_id = run_data["id"]
        assert run_data["status"] == RunStatus.FAILED.value
        assert run_data["report_id"] is None

        comp = next(s for s in run_data["steps"] if s["step_name"] == StepName.COMPETITOR.value)
        assert comp["error_category"] == ErrorCategory.SEARCH_EMPTY.value

        # Fix failure and call HTTP resume endpoint
        searcher.fail_keywords.clear()
        resumed = client.post(f"/api/admin/runs/{run_id}/resume?wait=true", headers=headers)
        assert resumed.status_code == 200
        resumed_data = resumed.json()
        assert resumed_data["status"] == RunStatus.READY_FOR_REVIEW.value
        assert resumed_data["report_id"] is not None

        # Cannot resume a non-FAILED run
        again = client.post(f"/api/admin/runs/{run_id}/resume?wait=true", headers=headers)
        assert again.status_code == 409
