"""Admin Wiki conflict & evolution resolution routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.errors import ConfigError
from app.deps import get_wiki_service, require_admin
from app.schemas.api import AdminConflictDTO, ResolveConflictRequest
from app.services.portal_store import Actor
from app.wiki.service import WikiService

router = APIRouter(prefix="/api/admin/conflicts", tags=["admin-conflicts"])
AdminActor = Annotated[Actor, Depends(require_admin)]
WikiDep = Annotated[WikiService | None, Depends(get_wiki_service)]


@router.get("", response_model=list[AdminConflictDTO])
async def list_conflicts(
    _actor: AdminActor,
    wiki: WikiDep,
    resolved: bool | None = None,
) -> list[AdminConflictDTO]:
    if wiki is None:
        raise ConfigError("Wiki service is not initialized.")
    return await wiki.list_admin_conflicts(resolved=resolved)


@router.post("/{conflict_id}/resolve", response_model=AdminConflictDTO)
async def resolve_conflict(
    conflict_id: int,
    body: ResolveConflictRequest,
    actor: AdminActor,
    wiki: WikiDep,
) -> AdminConflictDTO:
    if wiki is None:
        raise ConfigError("Wiki service is not initialized.")
    return await wiki.resolve_conflict(
        conflict_id,
        resolution=body.resolution,
        note=body.note,
        actor_id=actor.actor_id,
    )
