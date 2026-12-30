"""Request/response Pydantic DTOs with strict public/admin separation."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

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
    sources: list[PublicSourceItem]


# --- Admin Auth DTOs ---


class LoginRequest(BaseModel):
    password: str = Field(min_length=1)


class LoginResponse(BaseModel):
    token: str
    expires_at: datetime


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
