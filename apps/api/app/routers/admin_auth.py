"""Single-admin password authentication router."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.errors import UnauthorizedError
from app.core.security import issue_admin_token, verify_password
from app.deps import require_admin
from app.schemas.api import AuthMeResponse, LoginRequest, LoginResponse
from app.services.portal_store import Actor

router = APIRouter(prefix="/api/admin/auth", tags=["admin-auth"])
AdminActor = Annotated[Actor, Depends(require_admin)]


@router.post("/login", response_model=LoginResponse)
async def admin_login(body: LoginRequest, request: Request) -> LoginResponse:
    client_ip = request.client.host if request.client else "unknown"
    if not request.app.state.login_limiter.check_and_record(client_ip):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")

    env = request.app.state.settings
    if not verify_password(body.password, env.admin_password.get_secret_value()):
        raise UnauthorizedError("Invalid admin password.")

    token, expires_at = issue_admin_token(
        env.admin_session_secret.get_secret_value(),
        ttl_hours=env.admin_session_ttl_hours,
    )
    return LoginResponse(token=token, expires_at=expires_at)


@router.get("/me", response_model=AuthMeResponse)
async def admin_me(actor: AdminActor) -> AuthMeResponse:
    return AuthMeResponse(authenticated=True, actor_id=actor.actor_id)
