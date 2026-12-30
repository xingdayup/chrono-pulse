"""Single-admin password check, HMAC-SHA256 session tokens, and login rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from app.core.errors import ConfigError, UnauthorizedError


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(token: str) -> bytes:
    padding = "=" * (-len(token) % 4)
    return base64.urlsafe_b64decode(token + padding)


def verify_password(provided: str, expected: str) -> bool:
    if not expected or len(expected) < 12:
        raise ConfigError("ADMIN_PASSWORD must be configured with at least 12 characters.")
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def issue_admin_token(secret: str, *, ttl_hours: int = 24) -> tuple[str, datetime]:
    if not secret or len(secret) < 32:
        raise ConfigError("ADMIN_SESSION_SECRET must be configured with at least 32 characters.")
    now = datetime.now(UTC)
    exp_dt = now + timedelta(hours=ttl_hours)
    payload = {"sub": "admin", "iat": int(now.timestamp()), "exp": int(exp_dt.timestamp())}
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}", exp_dt


def verify_admin_token(token: str, secret: str) -> dict:
    if not secret or len(secret) < 32:
        raise UnauthorizedError("Admin session secret is not configured.")
    parts = token.split(".")
    if len(parts) != 2:
        raise UnauthorizedError("Malformed session token.")
    body, sig_b64 = parts
    expected_sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise UnauthorizedError("Invalid token encoding.") from exc
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise UnauthorizedError("Invalid token signature.")

    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception as exc:
        raise UnauthorizedError("Invalid token payload.") from exc

    if int(payload.get("exp") or 0) <= int(time.time()):
        raise UnauthorizedError("Session token expired.")
    return payload


class LoginRateLimiter:
    """Simple per-IP sliding-window limiter (default: 5 failed/total attempts per 60s)."""

    def __init__(self, *, max_attempts: int = 5, window_seconds: int = 60) -> None:
        self._max = max_attempts
        self._window = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, client_ip: str) -> bool:
        now = time.monotonic()
        bucket = self._buckets[client_ip]
        while bucket and now - bucket[0] > self._window:
            bucket.popleft()
        if len(bucket) >= self._max:
            return False
        bucket.append(now)
        return True
