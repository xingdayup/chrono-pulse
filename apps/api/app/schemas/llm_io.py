"""Structured JSON schemas for LLM inputs/outputs across pipeline steps."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from app.db.enums import ImpactLevel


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
    findings: list[DraftFinding] = Field(min_length=1)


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
