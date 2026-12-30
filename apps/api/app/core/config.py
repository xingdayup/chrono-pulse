"""Application configuration loaded strictly from environment / .env.

Secrets live exclusively here and must never be persisted to app_settings or returned raw.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_PARENTS = Path(__file__).resolve().parents
_REPO_ROOT = _PARENTS[4] if len(_PARENTS) > 4 else _PARENTS[min(2, len(_PARENTS) - 1)]
_DEFAULT_ENV_FILE = _REPO_ROOT / ".env"


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://jiumai:jiumai_dev@localhost:55433/jiumai"
    )

    # Local Artifact Storage
    artifact_dir: Path = Field(default=_REPO_ROOT / "data" / "artifacts")

    # Public Portal URL
    public_base_url: str = Field(default="http://localhost:3000")

    # Admin Single-Password Auth
    admin_password: SecretStr = Field(default=SecretStr(""))
    admin_session_secret: SecretStr = Field(default=SecretStr(""))
    admin_session_ttl_hours: int = Field(default=24, ge=1, le=168)

    # LLM & Search Providers
    deepseek_base_url: str = Field(default="https://api.deepseek.com")
    deepseek_model: str = Field(default="deepseek-v4-pro")
    deepseek_vision_model: str = Field(default="deepseek-flash")
    deepseek_api_key: SecretStr = Field(default=SecretStr(""))
    tavily_api_key: SecretStr = Field(default=SecretStr(""))

    # Monthly Schedule Defaults (overridable via app_settings)
    monthly_schedule_enabled: bool = Field(default=True)
    monthly_schedule_cron: str = Field(default="0 9 1 * *")
    monthly_schedule_timezone: str = Field(default="Asia/Shanghai")

    # Feishu Enterprise Self-Built App & Local Gateway
    feishu_app_id: str = Field(default="")
    feishu_app_secret: SecretStr = Field(default=SecretStr(""))
    feishu_reviewer_open_id: str = Field(default="")
    feishu_allowed_open_ids: str = Field(default="")
    feishu_gateway_url: str = Field(default="http://127.0.0.1:8787")
    internal_gateway_token: SecretStr = Field(default=SecretStr(""))

    def resolved_artifact_dir(self) -> Path:
        if self.artifact_dir.is_absolute():
            return self.artifact_dir
        return (_REPO_ROOT / self.artifact_dir).resolve()

    def masked_secret_status(self) -> dict[str, bool]:
        """Return read-only presence flags for sensitive credentials (never raw values)."""
        return {
            "deepseek_api_key_configured": bool(self.deepseek_api_key.get_secret_value().strip()),
            "tavily_api_key_configured": bool(self.tavily_api_key.get_secret_value().strip()),
            "admin_password_configured": len(self.admin_password.get_secret_value()) >= 12,
            "admin_session_secret_configured": len(self.admin_session_secret.get_secret_value())
            >= 32,
            "feishu_app_secret_configured": bool(self.feishu_app_secret.get_secret_value().strip()),
            "feishu_reviewer_configured": bool(self.feishu_reviewer_open_id.strip()),
        }


@lru_cache(maxsize=1)
def get_env_settings() -> EnvSettings:
    return EnvSettings()
