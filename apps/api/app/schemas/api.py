"""Request/response Pydantic DTOs with strict public/admin separation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.config import EffectiveConfig

# --- Public DTOs (strict allowlist: ONLY PUBLISHED content, ZERO internal paths/steps) ---


class PublicReportSummary(BaseModel):
    slug: str
    title: str
    run_type: str
    window_start: date
    window_end: date
    published_at: datetime | None
    summary: str | None


class PublicSourceItem(BaseModel):
    url: str
    title: str
    publisher: str | None
    published_at: date | None
    date_unknown: bool


class PublicChangeItem(BaseModel):
    entity_name: str
    entity_kind: str
    conflict_type: str
    summary: str
    resolved: bool


class PublicReportDetail(BaseModel):
    slug: str
    title: str
    run_type: str
    window_start: date
    window_end: date
    published_at: datetime | None
    published_version: int
    summary: str | None
    markdown: str
    changes: list[PublicChangeItem] = Field(default_factory=list)
    sources: list[PublicSourceItem]


class TimelineClaimDTO(BaseModel):
    id: int
    perspective: str
    claim_text: str
    metric_json: dict[str, Any] | None
    valid_from: date
    valid_to: date | None
    status: str
    superseded_by_id: int | None
    source_slug: str
    source_report_title: str
    evidence_url: str | None


class TimelineConflictDTO(BaseModel):
    id: int
    claim_a_id: int
    claim_b_id: int
    conflict_type: str
    summary: str
    resolved: bool


class TimelineEntityDTO(BaseModel):
    id: int
    kind: str
    canonical_name: str
    slug: str
    aliases: list[str]
    summary: str
    claims: list[TimelineClaimDTO]
    conflicts: list[TimelineConflictDTO]


class WikiSyncResultDTO(BaseModel):
    report_id: int
    run_id: int
    published_version: int
    entities_touched: int
    claims_inserted: int
    claims_superseded: int
    conflicts_recorded: int


class AdminConflictClaimDTO(BaseModel):
    id: int
    perspective: str
    claim_text: str
    metric_json: dict[str, Any] | None
    valid_from: date
    valid_to: date | None
    status: str
    source_slug: str
    source_report_id: int | None
    source_report_title: str
    evidence_url: str | None


class AdminConflictDTO(BaseModel):
    id: int
    entity_id: int
    entity_name: str
    entity_kind: str
    conflict_type: str
    summary: str
    resolved: bool
    created_at: datetime
    claim_a: AdminConflictClaimDTO
    claim_b: AdminConflictClaimDTO


class ResolveConflictRequest(BaseModel):
    resolution: str = Field(pattern=r"^(keep_a|keep_b|keep_both)$")
    note: str = Field(default="", max_length=500)


# --- Admin Auth DTOs ---


class LoginRequest(BaseModel):
    password: str = Field(min_length=1)


class LoginResponse(BaseModel):
    token: str
    expires_at: datetime


class AuthMeResponse(BaseModel):
    authenticated: bool
    actor_id: str


# --- Admin Runs DTOs ---


class CreateMonthlyRunRequest(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    wait: bool = Field(
        default=False,
        description="Await pipeline completion before returning (useful for tests/CLI).",
    )


class StepDTO(BaseModel):
    step_name: str
    status: str
    attempt: int
    error_category: str | None
    error_summary: str | None
    tokens_json: dict[str, Any] | None


class RunSummaryDTO(BaseModel):
    id: int
    run_type: str
    slug: str
    topic: str
    window_start: date
    window_end: date
    status: str
    total_input_tokens: int
    total_output_tokens: int
    estimated_cost_usd: str
    report_id: int | None = None
    report_status: str | None = None
    wiki_sync_status: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None


class RunDetailDTO(RunSummaryDTO):
    question: str
    config_snapshot: dict[str, Any]
    steps: list[StepDTO]


class CreateRunResponse(BaseModel):
    created: bool
    run: RunDetailDTO


# --- Admin Reports DTOs ---


class EvidenceAdminDTO(BaseModel):
    id: int
    perspective: str
    source_type: str
    url: str
    publisher: str | None
    title: str
    published_at: date | None
    date_unknown: bool
    source_location: str | None
    quoted_text: str
    snapshot_sha: str | None
    figure_sha: str | None


class FindingAdminDTO(BaseModel):
    id: int
    perspective: str
    statement: str
    analysis: str
    impact_level: str
    confidence: float
    evidence_ids: list[int]
    gate_passed: bool
    gate_reason: str | None


class ReportAdminDetailDTO(BaseModel):
    id: int
    run_id: int
    slug: str
    status: str
    title: str
    summary: str | None
    draft_markdown: str
    draft_version: int
    published_markdown: str | None
    published_version: int
    published_at: datetime | None
    review_note: str | None
    wiki_sync_status: str
    wiki_sync_error: str | None = None
    findings: list[FindingAdminDTO]
    evidences: list[EvidenceAdminDTO]


class UpdateDraftRequest(BaseModel):
    markdown: str = Field(min_length=1)
    expected_version: int = Field(ge=1)


class PublishReportRequest(BaseModel):
    expected_version: int = Field(ge=1)


class RejectReportRequest(BaseModel):
    note: str = Field(default="")
    expected_version: int = Field(ge=1)


# --- Admin Settings DTOs ---


class SchedulerStatusDTO(BaseModel):
    running: bool
    enabled: bool
    cron: str
    timezone: str
    next_run_time: datetime | None = None


class ReadonlyEnvInfoDTO(BaseModel):
    public_base_url: str
    deepseek_base_url: str
    feishu_app_id_configured: bool
    feishu_reviewer_configured: bool


class AdminSettingsResponseDTO(BaseModel):
    config: EffectiveConfig
    versions: dict[str, int]
    secrets_status: dict[str, bool]
    readonly_env: ReadonlyEnvInfoDTO
    scheduler: SchedulerStatusDTO


class UpdateSettingSectionRequest(BaseModel):
    value: dict[str, Any]
    expected_version: int = Field(ge=0)


# --- Internal Feishu Gateway -> API DTOs ---


class InternalFeishuMessageRequest(BaseModel):
    event_id: str = Field(default="", max_length=160)
    message_id: str = Field(min_length=1, max_length=160)
    chat_id: str = Field(min_length=1, max_length=128)
    chat_type: str = Field(default="p2p", max_length=32)
    sender_open_id: str = Field(min_length=1, max_length=128)
    text: str = Field(default="")
    mentioned_bot: bool = False
    wait: bool = Field(
        default=False,
        description="Await clarifier turn synchronously (useful for tests).",
    )


class InternalFeishuMessageResponse(BaseModel):
    status: str
    detail: str | None = None


class InternalFeishuCardActionRequest(BaseModel):
    event_id: str = Field(min_length=1, max_length=160)
    operator_open_id: str = Field(min_length=1, max_length=128)
    action: str = Field(pattern=r"^(publish|reject)$")
    report_id: int = Field(ge=1)
    draft_version: int = Field(ge=1)
    open_message_id: str | None = None
    note: str = Field(default="")
