"""Public anonymous read-only routes (strictly PUBLISHED content only)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import get_portal_store, get_wiki_service
from app.schemas.api import (
    PublicReportDetail,
    PublicReportSummary,
    TimelineClaimDTO,
    TimelineConflictDTO,
    TimelineEntityDTO,
)
from app.services.portal_store import PortalStore
from app.wiki.service import WikiService

router = APIRouter(prefix="/api/public", tags=["public"])
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]
WikiDep = Annotated[WikiService | None, Depends(get_wiki_service)]


@router.get("/reports", response_model=list[PublicReportSummary])
async def list_public_reports(
    store: StoreDep,
    type: str | None = None,
) -> list[PublicReportSummary]:
    return await store.list_published_reports(run_type=type)


@router.get("/reports/{slug}", response_model=PublicReportDetail)
async def get_public_report(
    slug: str,
    store: StoreDep,
) -> PublicReportDetail:
    return await store.get_published_report_by_slug(slug)


@router.get("/timeline", response_model=list[TimelineEntityDTO])
async def get_public_timeline(
    wiki: WikiDep,
    kind: str | None = None,
) -> list[TimelineEntityDTO]:
    if wiki is None:
        return []
    entities = await wiki.get_public_timeline(kind=kind)
    return [
        TimelineEntityDTO(
            id=e.id,
            kind=e.kind,
            canonical_name=e.canonical_name,
            slug=e.slug,
            aliases=e.aliases,
            summary=e.summary,
            claims=[
                TimelineClaimDTO(
                    id=c.id,
                    perspective=c.perspective,
                    claim_text=c.claim_text,
                    metric_json=c.metric_json,
                    valid_from=c.valid_from,
                    valid_to=c.valid_to,
                    status=c.status,
                    superseded_by_id=c.superseded_by_id,
                    source_slug=c.source_slug,
                    source_report_title=c.source_report_title,
                    evidence_url=c.evidence_url,
                )
                for c in e.claims
            ],
            conflicts=[
                TimelineConflictDTO(
                    id=cf.id,
                    claim_a_id=cf.claim_a_id,
                    claim_b_id=cf.claim_b_id,
                    conflict_type=cf.conflict_type,
                    summary=cf.summary,
                    resolved=cf.resolved,
                )
                for cf in e.conflicts
            ],
        )
        for e in entities
    ]
