"""Admin report review routes: inspect, save draft, publish/republish, reject."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import get_portal_store, require_admin
from app.schemas.api import (
    PublishReportRequest,
    RejectReportRequest,
    ReportAdminDetailDTO,
    UpdateDraftRequest,
)
from app.services.portal_store import Actor, PortalStore

router = APIRouter(prefix="/api/admin/reports", tags=["admin-reports"])
AdminActor = Annotated[Actor, Depends(require_admin)]
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]


@router.get("/{report_id}", response_model=ReportAdminDetailDTO)
async def get_report(
    report_id: int,
    _actor: AdminActor,
    store: StoreDep,
) -> ReportAdminDetailDTO:
    return await store.get_admin_report(report_id)


@router.put("/{report_id}/draft", response_model=ReportAdminDetailDTO)
async def update_draft(
    report_id: int,
    body: UpdateDraftRequest,
    actor: AdminActor,
    store: StoreDep,
) -> ReportAdminDetailDTO:
    return await store.save_draft(
        report_id,
        markdown=body.markdown,
        expected_version=body.expected_version,
        actor=actor,
    )


@router.post("/{report_id}/publish", response_model=ReportAdminDetailDTO)
async def publish_report(
    report_id: int,
    body: PublishReportRequest,
    actor: AdminActor,
    store: StoreDep,
) -> ReportAdminDetailDTO:
    return await store.publish_report(
        report_id,
        expected_version=body.expected_version,
        actor=actor,
    )


@router.post("/{report_id}/reject", response_model=ReportAdminDetailDTO)
async def reject_report(
    report_id: int,
    body: RejectReportRequest,
    actor: AdminActor,
    store: StoreDep,
) -> ReportAdminDetailDTO:
    return await store.reject_report(
        report_id,
        note=body.note,
        expected_version=body.expected_version,
        actor=actor,
    )
