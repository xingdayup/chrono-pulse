"""Effective non-secret configuration schema used for app_settings and config_snapshot."""

from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import EnvSettings
from app.retrieval.cninfo import DEFAULT_COMPANY_TICKERS, DEFAULT_COMPETITOR_TICKERS
from app.retrieval.policy import (
    DEFAULT_AUTHORITATIVE_DOMAINS,
    DEFAULT_COMPETITORS,
    DEFAULT_EXCLUDE_DOMAINS,
)


class TickerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=64)
    column: str = Field(default="szse", pattern=r"^(szse|sse)$")


class ScheduleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    cron: str = "0 9 1 * *"
    timezone: str = "Asia/Shanghai"

    @field_validator("cron")
    @classmethod
    def _validate_cron(cls, v: str) -> str:
        cleaned = v.strip()
        try:
            CronTrigger.from_crontab(cleaned)
        except Exception as exc:
            raise ValueError(f"Invalid 5-field cron expression {cleaned!r}: {exc}") from exc
        return cleaned

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, v: str) -> str:
        cleaned = v.strip()
        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone {cleaned!r}") from exc
        return cleaned


class PerspectiveRetrievalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authoritative_domains: list[str] = Field(default_factory=list)


class RetrievalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    perspectives: dict[str, PerspectiveRetrievalConfig] = Field(
        default_factory=lambda: {
            k: PerspectiveRetrievalConfig(authoritative_domains=list(v))
            for k, v in DEFAULT_AUTHORITATIVE_DOMAINS.items()
        }
    )
    exclude_domains: list[str] = Field(default_factory=lambda: list(DEFAULT_EXCLUDE_DOMAINS))
    competitors: list[str] = Field(default_factory=lambda: list(DEFAULT_COMPETITORS))
    company_tickers: list[TickerConfig] = Field(
        default_factory=lambda: [
            TickerConfig(code=t.code, name=t.name, column=t.column) for t in DEFAULT_COMPANY_TICKERS
        ]
    )
    competitor_tickers: list[TickerConfig] = Field(
        default_factory=lambda: [
            TickerConfig(code=t.code, name=t.name, column=t.column)
            for t in DEFAULT_COMPETITOR_TICKERS
        ]
    )
    cninfo_enabled: bool = True
    max_reflection_rounds: int = Field(default=1, ge=0, le=2)
    max_results_per_query: int = Field(default=6, ge=1, le=20)
    authoritative_quota: int = Field(default=3, ge=0, le=10)
    max_quote_chars: int = Field(default=200, ge=50, le=500)


class LlmConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text_model: str = Field(default="deepseek-v4-pro", min_length=1, max_length=128)
    fast_model: str = Field(default="deepseek-flash", min_length=1, max_length=128)
    vision_model: str = Field(default="deepseek-flash", min_length=1, max_length=128)
    vision_budget_per_perspective: int = Field(default=2, ge=0, le=5)


class ClarifierConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_rounds: int = Field(default=2, ge=1, le=3)
    session_ttl_minutes: int = Field(default=30, ge=5, le=180)


class FeishuConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_open_ids: list[str] = Field(default_factory=list)


SECTION_MODELS: dict[str, type[BaseModel]] = {
    "schedule": ScheduleConfig,
    "retrieval": RetrievalConfig,
    "llm": LlmConfig,
    "clarifier": ClarifierConfig,
    "feishu": FeishuConfig,
}


class EffectiveConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)
    clarifier: ClarifierConfig = Field(default_factory=ClarifierConfig)
    feishu: FeishuConfig = Field(default_factory=FeishuConfig)

    @classmethod
    def from_env_and_overrides(
        cls,
        env: EnvSettings,
        db_overrides: dict[str, dict] | None = None,
    ) -> EffectiveConfig:
        default_open_ids = [
            item.strip() for item in env.feishu_allowed_open_ids.split(",") if item.strip()
        ]
        base: dict[str, dict] = {
            "schedule": {
                "enabled": env.monthly_schedule_enabled,
                "cron": env.monthly_schedule_cron,
                "timezone": env.monthly_schedule_timezone,
            },
            "retrieval": RetrievalConfig().model_dump(),
            "llm": {
                "text_model": env.deepseek_model,
                "fast_model": env.deepseek_vision_model,
                "vision_model": env.deepseek_vision_model,
                "vision_budget_per_perspective": 2,
            },
            "clarifier": ClarifierConfig().model_dump(),
            "feishu": {"allowed_open_ids": default_open_ids},
        }
        for section, override in (db_overrides or {}).items():
            if section in base and isinstance(override, dict):
                base[section] = {**base[section], **override}
        return cls.model_validate(base)
