"""Protected admin artifact streaming route (DB-registered SHA-256 only)."""

from __future__ import annotations

import mimetypes
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse

from app.core.errors import NotFoundError
from app.deps import get_portal_store, require_admin
from app.services.portal_store import Actor, PortalStore
from app.storage.artifact_store import ArtifactStore

router = APIRouter(prefix="/api/admin/artifacts", tags=["admin-artifacts"])
AdminActor = Annotated[Actor, Depends(require_admin)]
StoreDep = Annotated[PortalStore, Depends(get_portal_store)]

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_MEDIA_TYPE_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


@router.get("/{sha256}")
async def get_admin_artifact(
    sha256: str,
    request: Request,
    _actor: AdminActor,
    store: StoreDep,
) -> FileResponse:
    normalized = sha256.strip().lower()
    if not _SHA256_RE.match(normalized):
        raise NotFoundError("Artifact not found.")

    if not await store.is_registered_artifact(normalized):
        raise NotFoundError("Artifact not found.")

    artifact_store: ArtifactStore = request.app.state.artifact_store
    try:
        file_path = artifact_store.path_of(normalized)
    except (FileNotFoundError, ValueError) as exc:
        raise NotFoundError("Artifact file missing.") from exc

    ext = file_path.suffix.lower()
    media_type = _MEDIA_TYPE_MAP.get(ext) or mimetypes.guess_type(file_path.name)[0]
    return FileResponse(
        path=file_path,
        media_type=media_type or "application/octet-stream",
        headers={
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": f'inline; filename="{file_path.name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
