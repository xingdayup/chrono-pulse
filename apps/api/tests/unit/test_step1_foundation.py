"""Unit tests for Step 1: config, clock, PostgreSQL models, Alembic, ArtifactStore, health."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

import app.db.models  # noqa: F401
from app.core.clock import month_window
from app.core.config import EnvSettings
from app.db.base import Base
from app.main import create_app
from app.storage.artifact_store import ArtifactStore


def test_env_settings_masks_secrets() -> None:
    env = EnvSettings(
        _env_file=None,
        deepseek_api_key="sk-secret-value",
        tavily_api_key="",
        admin_password="super-secret-password-123",
        admin_session_secret="a" * 32,
    )
    status = env.masked_secret_status()
    assert status["deepseek_api_key_configured"] is True
    assert status["admin_password_configured"] is True
    assert status["admin_session_secret_configured"] is True
    assert status["tavily_api_key_configured"] is False
    assert "sk-secret-value" not in str(status)


def test_month_window_boundaries() -> None:
    assert month_window("2026-11") == (date(2026, 11, 1), date(2026, 11, 30))
    assert month_window("2024-02") == (date(2024, 2, 1), date(2024, 2, 29))
    with pytest.raises(ValueError):
        month_window("2026-13")
    with pytest.raises(ValueError):
        month_window("2026/11")


def test_artifact_store_dedup_and_traversal_guard(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    payload = b"%PDF-1.4 sample bytes"
    ref1 = store.put(payload, ".PDF")
    ref2 = store.put(payload, "pdf")
    assert ref1 == ref2
    assert len(ref1.sha256) == 64
    assert store.read_bytes(ref1.sha256) == payload
    assert store.path_of(ref1.sha256, ext="pdf").is_relative_to(store.root)

    for bad_sha in ("../secret", "abc123", "g" * 64, "a" * 63):
        with pytest.raises(ValueError):
            store.path_of(bad_sha)

    with pytest.raises(ValueError):
        store.put(b"x", "../evil")


def test_minimal_core_models_compile_for_postgresql() -> None:
    expected_tables = {
        "research_runs",
        "research_steps",
        "evidences",
        "findings",
        "reports",
        "app_settings",
        "audit_logs",
        "knowledge_entities",
        "knowledge_claims",
        "knowledge_conflicts",
        "feishu_sessions",
        "inbound_events",
    }
    assert set(Base.metadata.tables.keys()) == expected_tables

    pg = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=pg))
        assert f"CREATE TABLE {table.name}" in ddl


def test_alembic_initial_revision_chain() -> None:
    api_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(api_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(api_root / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert heads == ["0003_feishu_sessions_events"]


def test_health_endpoint(tmp_path: Path) -> None:
    env = EnvSettings(artifact_dir=tmp_path / "artifacts")
    client = TestClient(create_app(env))
    with client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "service": "jiumai-api"}
