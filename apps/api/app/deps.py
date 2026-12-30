"""FastAPI dependency helpers for admin, internal gateway, store, runner, wiki, and Feishu."""

from __future__ import annotations

import hmac

from fastapi import Header, Request

from app.core.errors import UnauthorizedError
from app.core.security import verify_admin_token
from app.engine.clarifier import ClarifierService
from app.engine.runner import Runner
from app.feishu.store import FeishuStore
from app.scheduler import MonthlyScheduler
from app.services.notifier import NotifierService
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


def get_feishu_store(request: Request) -> FeishuStore | None:
    return getattr(request.app.state, "feishu_store", None)


def get_clarifier(request: Request) -> ClarifierService | None:
    return getattr(request.app.state, "clarifier", None)


def get_notifier(request: Request) -> NotifierService | None:
    return getattr(request.app.state, "notifier", None)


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


def require_internal_token(
    request: Request,
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    expected = request.app.state.settings.internal_gateway_token.get_secret_value().strip()
    if not expected:
        raise UnauthorizedError("Internal gateway token is not configured.")
    provided = (x_internal_token or "").strip()
    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise UnauthorizedError("Invalid internal gateway token.")
