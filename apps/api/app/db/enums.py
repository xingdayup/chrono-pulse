"""Domain enumerations shared across models, engine, and schemas."""

from __future__ import annotations

from enum import StrEnum


class RunType(StrEnum):
    MONTHLY = "MONTHLY"
    SPECIAL = "SPECIAL"


class RunStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class StepName(StrEnum):
    PLAN = "PLAN"
    POLITICS = "POLITICS"
    MARKET = "MARKET"
    COMPETITOR = "COMPETITOR"
    CUSTOMER = "CUSTOMER"
    COMPANY = "COMPANY"
    EVIDENCE_GATE = "EVIDENCE_GATE"
    SYNTHESIS = "SYNTHESIS"


PERSPECTIVE_STEPS: tuple[StepName, ...] = (
    StepName.POLITICS,
    StepName.MARKET,
    StepName.COMPETITOR,
    StepName.CUSTOMER,
    StepName.COMPANY,
)


class StepStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class ReportStatus(StrEnum):
    DRAFT = "DRAFT"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"


class EvidenceSourceType(StrEnum):
    HTML = "HTML"
    PDF = "PDF"
    PDF_TABLE = "PDF_TABLE"
    PDF_FIGURE = "PDF_FIGURE"


class ImpactLevel(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ErrorCategory(StrEnum):
    UPSTREAM_RATE_LIMIT = "UPSTREAM_RATE_LIMIT"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    SEARCH_EMPTY = "SEARCH_EMPTY"
    FETCH_BLOCKED = "FETCH_BLOCKED"
    FETCH_FAILED = "FETCH_FAILED"
    PARSE_FAILED = "PARSE_FAILED"
    LLM_INVALID_OUTPUT = "LLM_INVALID_OUTPUT"
    CITATION_INVALID = "CITATION_INVALID"
    GATE_ALL_REJECTED = "GATE_ALL_REJECTED"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    INTERRUPTED = "INTERRUPTED"
    INTERNAL = "INTERNAL"


class WikiSyncStatus(StrEnum):
    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
