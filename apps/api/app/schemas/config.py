"""Effective non-secret configuration schema used for config_snapshot."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.core.config import EnvSettings
from app.retrieval.cninfo import DEFAULT_COMPANY_TICKERS, DEFAULT_COMPETITOR_TICKERS
from app.retrieval.policy import (
    DEFAULT_AUTHORITATIVE_DOMAINS,
    DEFAULT_COMPETITORS,
    DEFAULT_EXCLUDE_DOMAINS,
)


class TickerConfig(BaseModel):
    code: str
    name: str
    column: str = "szse"


class ScheduleConfig(BaseModel):
    enabled: bool = True
    cron: str = "0 9 1 * *"
    timezone: str = "Asia/Shanghai"


class PerspectiveRetrievalConfig(BaseModel):
    authoritative_domains: list[str] = Field(default_factory=list)


class RetrievalConfig(BaseModel):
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
    text_model: str = "deepseek-v4-pro"
    fast_model: str = "deepseek-flash"
    vision_model: str = "deepseek-flash"
    vision_budget_per_perspective: int = Field(default=2, ge=0, le=5)


class EffectiveConfig(BaseModel):
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)

    @classmethod
    def from_env_and_overrides(
        cls,
        env: EnvSettings,
        db_overrides: dict[str, dict] | None = None,
    ) -> EffectiveConfig:
        base = {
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
        }
        for section, override in (db_overrides or {}).items():
            if section in base and isinstance(override, dict):
                base[section] = {**base[section], **override}
        return cls.model_validate(base)
