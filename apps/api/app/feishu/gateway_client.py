"""Async HTTP client talking to the local thin Node TS feishu-gateway."""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)


class FeishuGatewayClient(Protocol):
    async def send_text(
        self, *, receive_id_type: str, receive_id: str, text: str
    ) -> str | None: ...

    async def send_card(
        self, *, receive_id_type: str, receive_id: str, card: dict[str, Any]
    ) -> str | None: ...

    async def update_card(self, *, message_id: str, card: dict[str, Any]) -> bool: ...


class HttpFeishuGatewayClient:
    """Forwards outbound send/update-card commands to apps/feishu-gateway."""

    def __init__(
        self,
        *,
        gateway_url: str,
        internal_token: str,
        timeout_s: float = 5.0,
    ) -> None:
        self._base_url = gateway_url.rstrip("/")
        self._token = internal_token.strip()
        self._timeout = timeout_s

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._token)

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Internal-Token": self._token,
        }

    async def send_text(
        self, *, receive_id_type: str, receive_id: str, text: str
    ) -> str | None:
        if not self.configured or not receive_id.strip():
            return None
        payload = {
            "receive_id_type": receive_id_type,
            "receive_id": receive_id.strip(),
            "msg_type": "text",
            "content": json.dumps({"text": text}, ensure_ascii=False),
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, trust_env=False) as client:
                resp = await client.post(
                    f"{self._base_url}/send", headers=self._headers(), json=payload
                )
                resp.raise_for_status()
                return (resp.json() or {}).get("message_id")
        except Exception as exc:
            logger.warning("Feishu gateway /send (text) failed: %s: %s", type(exc).__name__, exc)
            return None

    async def send_card(
        self, *, receive_id_type: str, receive_id: str, card: dict[str, Any]
    ) -> str | None:
        if not self.configured or not receive_id.strip():
            return None
        payload = {
            "receive_id_type": receive_id_type,
            "receive_id": receive_id.strip(),
            "msg_type": "interactive",
            "content": card,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, trust_env=False) as client:
                resp = await client.post(
                    f"{self._base_url}/send", headers=self._headers(), json=payload
                )
                resp.raise_for_status()
                return (resp.json() or {}).get("message_id")
        except Exception as exc:
            logger.warning("Feishu gateway /send (card) failed: %s: %s", type(exc).__name__, exc)
            return None

    async def update_card(self, *, message_id: str, card: dict[str, Any]) -> bool:
        if not self.configured or not message_id.strip():
            return False
        payload = {"message_id": message_id.strip(), "card": card}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, trust_env=False) as client:
                resp = await client.post(
                    f"{self._base_url}/update-card", headers=self._headers(), json=payload
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            logger.warning("Feishu gateway /update-card failed: %s: %s", type(exc).__name__, exc)
            return False
