"""Admin run orchestration routes: monthly trigger, run inspection, and checkpoint resume."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.errors import ConflictError
from app.db.enums import RunStatus
from app.deps import get_portal_store, get_runner, require_admin
from app.engine.runner import Runner
from app.schemas.api import (
    CreateMonthlyRunRequest,
    CreateRunResponse,
    RunDetailDTO,
    RunSummaryDTO,
)
from app.services.portal_store import Actor, PortalStore

router = APIRouter(prefix="/api/admin/runs", tags=["admin-runs"])
AdminActor = Annotated[Actor, Depends(require_admin)]
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]
RunnerDep = Annotated[Runner, Depends(get_runner)]


def _schedule_background(request: Request, coro) -> None:
    tasks: set[asyncio.Task] = request.app.state.bg_tasks
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)


@router.post("/monthly", response_model=CreateRunResponse)
async def create_monthly_run(
    body: CreateMonthlyRunRequest,
    request: Request,
    _actor: AdminActor,
    store: StoreDep,
    runner: RunnerDep,
) -> CreateRunResponse:
    eff_cfg = await store.load_effective_config(request.app.state.settings)
    run_detail, created = await store.create_monthly_run(
        body.month, eff_cfg.model_dump(mode="json")
    )
    if created:
        if body.wait:
            await runner.start(run_detail.id)
            run_detail = await store.get_run_detail(run_detail.id)
        else:
            _schedule_background(request, runner.start(run_detail.id))
    return CreateRunResponse(created=created, run=run_detail)


@router.get("", response_model=list[RunSummaryDTO])
async def list_runs(
    _actor: AdminActor,
    store: StoreDep,
    status: str | None = None,
) -> list[RunSummaryDTO]:
    return await store.list_runs(status=status)


@router.get("/{run_id}", response_model=RunDetailDTO)
async def get_run(
    run_id: int,
    _actor: AdminActor,
    store: StoreDep,
) -> RunDetailDTO:
    return await store.get_run_detail(run_id)


@router.post("/{run_id}/resume", response_model=RunDetailDTO)
async def resume_run(
    run_id: int,
    request: Request,
    _actor: AdminActor,
    store: StoreDep,
    runner: RunnerDep,
    wait: bool = False,
) -> RunDetailDTO:
    detail = await store.get_run_detail(run_id)
    if detail.status != RunStatus.FAILED.value:
        raise ConflictError(f"Only FAILED runs can be resumed (current status: {detail.status}).")
    if wait:
        await runner.resume(run_id)
        return await store.get_run_detail(run_id)
    _schedule_background(request, runner.resume(run_id))
    return detail
