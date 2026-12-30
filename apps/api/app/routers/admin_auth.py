"""Single-admin password authentication router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.core.errors import UnauthorizedError
from app.core.security import issue_admin_token, verify_password
from app.schemas.api import LoginRequest, LoginResponse

router = APIRouter(prefix="/api/admin/auth", tags=["admin-auth"])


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
