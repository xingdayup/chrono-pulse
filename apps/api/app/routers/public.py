"""Public anonymous read-only routes (strictly PUBLISHED content only)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import get_portal_store
from app.schemas.api import PublicReportDetail, PublicReportSummary
from app.services.portal_store import PortalStore

router = APIRouter(prefix="/api/public", tags=["public"])
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]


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
