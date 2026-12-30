"""Admin report review routes: inspect, save draft, publish/republish, reject."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.errors import ConfigError
from app.deps import get_notifier, get_portal_store, get_wiki_service, require_admin
from app.schemas.api import (
    PublishReportRequest,
    RejectReportRequest,
    ReportAdminDetailDTO,
    UpdateDraftRequest,
    WikiSyncResultDTO,
)
from app.services.notifier import NotifierService
from app.services.portal_store import Actor, PortalStore
from app.wiki.service import WikiService

router = APIRouter(prefix="/api/admin/reports", tags=["admin-reports"])
AdminActor = Annotated[Actor, Depends(require_admin)]
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]
WikiDep = Annotated[WikiService | None, Depends(get_wiki_service)]
NotifierDep = Annotated[NotifierService | None, Depends(get_notifier)]


async def _safe_wiki_sync(wiki: WikiService, report_id: int) -> None:
    try:
        await wiki.sync_report(report_id)
    except Exception:
        # Failure is already persisted on reports.wiki_sync_status/error; never fail publish
        pass


async def _safe_card_sync(notifier: NotifierService, report: ReportAdminDetailDTO) -> None:
    try:
        await notifier.sync_card_after_web_action(report)
    except Exception:
        pass


def _schedule_wiki_sync(request: Request, wiki: WikiService, report_id: int) -> None:
    tasks: set[asyncio.Task] = request.app.state.bg_tasks
    task = asyncio.create_task(_safe_wiki_sync(wiki, report_id))
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def _schedule_card_sync(
    request: Request, notifier: NotifierService | None, report: ReportAdminDetailDTO
) -> None:
    if notifier is None:
        return
    tasks: set[asyncio.Task] = request.app.state.bg_tasks
    task = asyncio.create_task(_safe_card_sync(notifier, report))
    tasks.add(task)
    task.add_done_callback(tasks.discard)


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
    request: Request,
    actor: AdminActor,
    store: StoreDep,
    wiki: WikiDep,
    notifier: NotifierDep,
    wait_wiki: bool = False,
) -> ReportAdminDetailDTO:
    result = await store.publish_report(
        report_id,
        expected_version=body.expected_version,
        actor=actor,
    )
    _schedule_card_sync(request, notifier, result)
    if wiki is not None:
        if wait_wiki:
            await _safe_wiki_sync(wiki, report_id)
            result = await store.get_admin_report(report_id)
        else:
            _schedule_wiki_sync(request, wiki, report_id)
    return result


@router.post("/{report_id}/wiki-sync", response_model=WikiSyncResultDTO)
async def sync_report_wiki(
    report_id: int,
    _actor: AdminActor,
    wiki: WikiDep,
) -> WikiSyncResultDTO:
    if wiki is None:
        raise ConfigError("Wiki service is not initialized.")
    res = await wiki.sync_report(report_id)
    return WikiSyncResultDTO(
        report_id=res.report_id,
        run_id=res.run_id,
        published_version=res.published_version,
        entities_touched=res.entities_touched,
        claims_inserted=res.claims_inserted,
        claims_superseded=res.claims_superseded,
        conflicts_recorded=res.conflicts_recorded,
    )


@router.post("/{report_id}/reject", response_model=ReportAdminDetailDTO)
async def reject_report(
    report_id: int,
    body: RejectReportRequest,
    request: Request,
    actor: AdminActor,
    store: StoreDep,
    notifier: NotifierDep,
) -> ReportAdminDetailDTO:
    result = await store.reject_report(
        report_id,
        note=body.note,
        expected_version=body.expected_version,
        actor=actor,
    )
    _schedule_card_sync(request, notifier, result)
    return result
