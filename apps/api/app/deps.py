"""FastAPI dependency helpers for admin auth, store, runner, wiki, and scheduler access."""

from __future__ import annotations

from fastapi import Header, Request

from app.core.errors import UnauthorizedError
from app.core.security import verify_admin_token
from app.engine.runner import Runner
from app.scheduler import MonthlyScheduler
from app.services.portal_store import Actor, PortalStore
from app.wiki.service import WikiService


def get_portal_store(request: Request) -> PortalStore:
    return request.app.state.portal_store


def get_runner(request: Request) -> Runner:
    return request.app.state.runner


def get_wiki_service(request: Request) -> WikiService | None:
    return getattr(request.app.state, "wiki_service", None)


def get_scheduler(request: Request) -> MonthlyScheduler | None:
    return getattr(request.app.state, "scheduler", None)


def require_admin(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Actor:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing Bearer admin token.")
    token = authorization.split(" ", 1)[1].strip()
    secret = request.app.state.settings.admin_session_secret.get_secret_value()
    verify_admin_token(token, secret)
    return Actor(actor_type="admin", actor_id="admin")
