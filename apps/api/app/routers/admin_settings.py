"""Admin dynamic settings routes with optimistic locking & hot schedule reload."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.deps import get_portal_store, get_scheduler, require_admin
from app.scheduler import MonthlyScheduler
from app.schemas.api import (
    AdminSettingsResponseDTO,
    ReadonlyEnvInfoDTO,
    SchedulerStatusDTO,
    UpdateSettingSectionRequest,
)
from app.services.portal_store import Actor, PortalStore

router = APIRouter(prefix="/api/admin/settings", tags=["admin-settings"])
AdminActor = Annotated[Actor, Depends(require_admin)]
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]
SchedulerDep = Annotated[MonthlyScheduler | None, Depends(get_scheduler)]


def _build_response(
    request: Request,
    *,
    config,
    versions: dict[str, int],
    scheduler: MonthlyScheduler | None,
) -> AdminSettingsResponseDTO:
    env = request.app.state.settings
    sched_status = (
        scheduler.status()
        if scheduler is not None
        else SchedulerStatusDTO(
            running=False,
            enabled=config.schedule.enabled,
            cron=config.schedule.cron,
            timezone=config.schedule.timezone,
            next_run_time=None,
        )
    )
    return AdminSettingsResponseDTO(
        config=config,
        versions=versions,
        secrets_status=env.masked_secret_status(),
        readonly_env=ReadonlyEnvInfoDTO(
            public_base_url=env.public_base_url,
            deepseek_base_url=env.deepseek_base_url,
            feishu_app_id_configured=bool(env.feishu_app_id.strip()),
            feishu_reviewer_configured=bool(env.feishu_reviewer_open_id.strip()),
        ),
        scheduler=sched_status,
    )


@router.get("", response_model=AdminSettingsResponseDTO)
async def get_settings(
    request: Request,
    _actor: AdminActor,
    store: StoreDep,
    scheduler: SchedulerDep,
) -> AdminSettingsResponseDTO:
    config, versions = await store.get_settings_bundle(request.app.state.settings)
    return _build_response(request, config=config, versions=versions, scheduler=scheduler)


@router.put("/{section}", response_model=AdminSettingsResponseDTO)
async def update_setting_section(
    section: str,
    body: UpdateSettingSectionRequest,
    request: Request,
    actor: AdminActor,
    store: StoreDep,
    scheduler: SchedulerDep,
) -> AdminSettingsResponseDTO:
    config, versions = await store.update_setting_section(
        section,
        value=body.value,
        expected_version=body.expected_version,
        env=request.app.state.settings,
        actor=actor,
    )
    if section == "schedule" and scheduler is not None:
        scheduler.reschedule(config.schedule)
    return _build_response(request, config=config, versions=versions, scheduler=scheduler)
