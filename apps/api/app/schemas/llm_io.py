"""Structured JSON schemas for LLM inputs/outputs across pipeline steps."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.db.enums import EntityKind, ImpactLevel


def _trim_list(limit: int):
    def _fn(v):
        if isinstance(v, list):
            return [x for x in v if str(x).strip()][:limit]
        return v

    return _fn


def _normalize_impact(v):
    if isinstance(v, str):
        return v.strip().upper()
    return v


class PerspectivePlan(BaseModel):
    perspective: str
    focus_questions: Annotated[list[str], BeforeValidator(_trim_list(5))] = Field(min_length=1)
    search_queries: Annotated[list[str], BeforeValidator(_trim_list(4))] = Field(min_length=1)


class PlanOutput(BaseModel):
    topic_summary: str
    perspectives: list[PerspectivePlan] = Field(min_length=5, max_length=5)


class CitationRef(BaseModel):
    source_index: int = Field(ge=0)
    excerpt_index: int = Field(ge=0)


class DraftFinding(BaseModel):
    statement: str = Field(min_length=5)
    analysis: str = Field(min_length=5)
    impact_level: Annotated[ImpactLevel, BeforeValidator(_normalize_impact)] = ImpactLevel.MEDIUM
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[CitationRef] = Field(min_length=1)


class PerspectiveDraftOutput(BaseModel):
    findings: list[DraftFinding] = Field(default_factory=list)


class GapReflectionOutput(BaseModel):
    sufficient: bool
    missing_aspects: Annotated[list[str], BeforeValidator(_trim_list(3))] = Field(
        default_factory=list
    )
    follow_up_queries: Annotated[list[str], BeforeValidator(_trim_list(2))] = Field(
        default_factory=list
    )


class GateVerdict(BaseModel):
    finding_index: int = Field(ge=0)
    passed: bool
    reason: str


class SemanticGateOutput(BaseModel):
    verdicts: list[GateVerdict]


class SynthesisOutput(BaseModel):
    title: str = Field(min_length=4)
    summary: str = Field(min_length=10)
    body_markdown: str = Field(min_length=20)


def _normalize_enum_str(v: Any) -> Any:
    if isinstance(v, str):
        return v.strip().upper()
    return v


class ExtractedWikiClaim(BaseModel):
    existing_entity_id: int | None = None
    entity_kind: Annotated[EntityKind, BeforeValidator(_normalize_enum_str)]
    canonical_name: str = Field(min_length=2, max_length=200)
    aliases: list[str] = Field(default_factory=list)
    entity_summary: str = Field(default="")
    perspective: Annotated[str, BeforeValidator(_normalize_enum_str)]
    claim_text: str = Field(min_length=6)
    metric_json: dict[str, Any] | None = None
    valid_from: date | None = None
    status: Annotated[
        Literal["DRAFT_OPINION", "ACTIVE"],
        BeforeValidator(_normalize_enum_str),
    ] = "ACTIVE"
    ref_numbers: list[int] = Field(default_factory=list)


class WikiCompileOutput(BaseModel):
    claims: list[ExtractedWikiClaim] = Field(default_factory=list)


class ClaimLintRelation(BaseModel):
    new_claim_index: int = Field(ge=0)
    existing_claim_id: int = Field(ge=1)
    relation: Annotated[
        Literal["POLICY_UPDATE", "METRIC_CHANGE", "CONTRADICTION", "DUPLICATE", "UNRELATED"],
        BeforeValidator(_normalize_enum_str),
    ]
    summary: str = Field(min_length=2)


class EntityLintOutput(BaseModel):
    relations: list[ClaimLintRelation] = Field(default_factory=list)


def _coerce_optional_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _coerce_optional_date(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return value


class ClarifyDecisionOutput(BaseModel):
    ready: bool
    topic: Annotated[str, BeforeValidator(_coerce_optional_str)] = Field(
        default="", max_length=200
    )
    question: Annotated[str, BeforeValidator(_coerce_optional_str)] = Field(
        default="", max_length=1000
    )
    window_start: Annotated[date | None, BeforeValidator(_coerce_optional_date)] = None
    window_end: Annotated[date | None, BeforeValidator(_coerce_optional_date)] = None
    clarifying_question: str | None = None
    reason: Annotated[str, BeforeValidator(_coerce_optional_str)] = Field(default="")


class FigureInsightOutput(BaseModel):
    is_meaningful_chart: bool
    title: Annotated[str, BeforeValidator(_coerce_optional_str)] = Field(
        default="", max_length=200
    )
    summary: Annotated[str, BeforeValidator(_coerce_optional_str)] = Field(
        default="", max_length=400
    )
    key_metrics: list[str] = Field(default_factory=list)
