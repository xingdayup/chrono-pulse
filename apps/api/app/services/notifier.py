"""Outbound Feishu notification coordinator for review cards, alerts, and card syncing."""

from __future__ import annotations

import logging

from app.core.config import EnvSettings
from app.db.enums import ReportStatus
from app.feishu.cards import (
    build_accepted_card,
    build_failure_alert_card,
    build_published_card,
    build_rejected_card,
    build_review_card,
)
from app.feishu.gateway_client import FeishuGatewayClient
from app.feishu.store import FeishuStore
from app.schemas.api import PublicChangeItem, ReportAdminDetailDTO, RunDetailDTO

logger = logging.getLogger(__name__)


class NotifierService:
    """Sends Feishu review/accepted/alert cards and syncs card status after Web edits."""

    def __init__(
        self,
        *,
        env: EnvSettings,
        gateway: FeishuGatewayClient,
        feishu_store: FeishuStore,
    ) -> None:
        self._env = env
        self._gateway = gateway
        self._feishu_store = feishu_store

    async def send_reply_text(
        self, *, chat_id: str, chat_type: str, user_open_id: str, text: str
    ) -> str | None:
        if chat_type == "group" and chat_id:
            return await self._gateway.send_text(
                receive_id_type="chat_id", receive_id=chat_id, text=text
            )
        return await self._gateway.send_text(
            receive_id_type="open_id", receive_id=user_open_id, text=text
        )

    async def send_accepted_card(
        self, *, chat_id: str, chat_type: str, user_open_id: str, run: RunDetailDTO
    ) -> str | None:
        card = build_accepted_card(run=run, public_base_url=self._env.public_base_url)
        if chat_type == "group" and chat_id:
            return await self._gateway.send_card(
                receive_id_type="chat_id", receive_id=chat_id, card=card
            )
        return await self._gateway.send_card(
            receive_id_type="open_id", receive_id=user_open_id, card=card
        )

    async def notify_run_ready(
        self,
        *,
        report: ReportAdminDetailDTO,
        run_id: int,
        changes: list[PublicChangeItem] | None = None,
    ) -> None:
        """Send review card to FEISHU_REVIEWER_OPEN_ID and optionally notify SPECIAL initiator."""
        reviewer = self._env.feishu_reviewer_open_id.strip()
        if reviewer:
            card = build_review_card(
                report=report,
                public_base_url=self._env.public_base_url,
                changes=changes,
            )
            msg_id = await self._gateway.send_card(
                receive_id_type="open_id", receive_id=reviewer, card=card
            )
            if msg_id:
                await self._feishu_store.set_report_feishu_message_id(report.id, msg_id)

        ctx = await self._feishu_store.get_run_feishu_context(run_id)
        if ctx:
            initiator = str(ctx.get("initiator_open_id") or "").strip()
            if initiator and initiator != reviewer:
                await self.send_reply_text(
                    chat_id=str(ctx.get("chat_id") or ""),
                    chat_type=str(ctx.get("chat_type") or "p2p"),
                    user_open_id=initiator,
                    text=(
                        f"您发起的专题调研《{report.title}》已完成五情取证与门禁核验，"
                        "已推送给指定审核人审校，审核通过后将同步上线公开情报站。"
                    ),
                )

    async def notify_run_failed(self, run: RunDetailDTO) -> None:
        """Send failure attribution alert card to FEISHU_REVIEWER_OPEN_ID."""
        reviewer = self._env.feishu_reviewer_open_id.strip()
        if not reviewer:
            return
        card = build_failure_alert_card(run=run, public_base_url=self._env.public_base_url)
        await self._gateway.send_card(receive_id_type="open_id", receive_id=reviewer, card=card)

    async def sync_card_after_web_action(self, report: ReportAdminDetailDTO) -> None:
        """Update the original Feishu review card in-place when published/rejected via Web UI."""
        msg_id = await self._feishu_store.get_report_feishu_message_id(report.id)
        if not msg_id:
            return
        if report.status == ReportStatus.PUBLISHED.value:
            card = build_published_card(report=report, public_base_url=self._env.public_base_url)
            await self._gateway.update_card(message_id=msg_id, card=card)
        elif report.status == ReportStatus.REJECTED.value:
            card = build_rejected_card(report=report, public_base_url=self._env.public_base_url)
            await self._gateway.update_card(message_id=msg_id, card=card)
