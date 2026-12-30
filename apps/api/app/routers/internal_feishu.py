"""Internal Feishu gateway endpoints (X-Internal-Token protected).

- POST /api/internal/feishu/message     -> fast 202 Accepted (dedup + allowlist + background ReAct)
- POST /api/internal/feishu/card-action -> <2.5s sync transaction + Card JSON 2.0 response
"""

from __future__ import annotations

import asyncio
import hmac
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from app.core.errors import ConfigError, ConflictError, NotFoundError
from app.deps import (
    get_clarifier,
    get_feishu_store,
    get_notifier,
    get_portal_store,
    get_wiki_service,
    require_internal_token,
)
from app.engine.clarifier import ClarifierService
from app.feishu.cards import (
    build_published_card,
    build_rejected_card,
    wrap_callback_response,
)
from app.feishu.store import FeishuStore
from app.routers.admin_reports import _schedule_wiki_sync
from app.schemas.api import (
    InternalFeishuCardActionRequest,
    InternalFeishuMessageRequest,
    InternalFeishuMessageResponse,
)
from app.services.notifier import NotifierService
from app.services.portal_store import Actor, PortalStore
from app.wiki.service import WikiService

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/internal/feishu",
    tags=["internal-feishu"],
    dependencies=[Depends(require_internal_token)],
)

StoreDep = Annotated[PortalStore, Depends(get_portal_store)]
FeishuStoreDep = Annotated[FeishuStore | None, Depends(get_feishu_store)]
ClarifierDep = Annotated[ClarifierService | None, Depends(get_clarifier)]
NotifierDep = Annotated[NotifierService | None, Depends(get_notifier)]
WikiDep = Annotated[WikiService | None, Depends(get_wiki_service)]


async def _run_clarifier_safe(
    clarifier: ClarifierService,
    notifier: NotifierService | None,
    *,
    chat_id: str,
    chat_type: str,
    sender_open_id: str,
    text: str,
) -> None:
    try:
        await clarifier.handle_message(
            chat_id=chat_id,
            chat_type=chat_type,
            user_open_id=sender_open_id,
            text=text,
        )
    except Exception as exc:
        logger.exception("Clarifier background handling failed for chat=%s", chat_id)
        if notifier is not None:
            reason = str(exc).strip() or type(exc).__name__
            if len(reason) > 160:
                reason = reason[:157] + "..."
            try:
                await notifier.send_reply_text(
                    chat_id=chat_id,
                    chat_type=chat_type,
                    user_open_id=sender_open_id,
                    text=(
                        f"专题澄清请求暂时失败：{reason}\n"
                        "请稍后重试，或发送「重新开始」切换新主题。"
                    ),
                )
            except Exception:
                logger.exception("Failed to send clarifier error fallback reply")


@router.post("/message", status_code=202, response_model=InternalFeishuMessageResponse)
async def inbound_feishu_message(
    body: InternalFeishuMessageRequest,
    request: Request,
    store: StoreDep,
    feishu_store: FeishuStoreDep,
    clarifier: ClarifierDep,
    notifier: NotifierDep,
) -> InternalFeishuMessageResponse:
    if feishu_store is None or clarifier is None:
        raise ConfigError("Feishu intake services are not initialized.")

    # 1. Atomic deduplication (prefer message_id/event_id)
    dedup_key = body.message_id.strip() or body.event_id.strip()
    is_new = await feishu_store.record_inbound_event(source="feishu_message", event_key=dedup_key)
    if not is_new:
        return InternalFeishuMessageResponse(status="duplicate")

    # 2. Group chats require explicit @bot mention
    if body.chat_type == "group" and not body.mentioned_bot:
        return InternalFeishuMessageResponse(status="ignored_not_mentioned")

    # 3. Allowlist check (allowed_open_ids union {reviewer})
    env = request.app.state.settings
    eff = await store.load_effective_config(env)
    allowed = {oid.strip() for oid in eff.feishu.allowed_open_ids if oid.strip()}
    if env.feishu_reviewer_open_id.strip():
        allowed.add(env.feishu_reviewer_open_id.strip())

    sender = body.sender_open_id.strip()
    if sender not in allowed:
        if body.chat_type == "p2p" and notifier is not None:
            tasks: set[asyncio.Task] = request.app.state.bg_tasks
            t = asyncio.create_task(
                notifier.send_reply_text(
                    chat_id=body.chat_id,
                    chat_type=body.chat_type,
                    user_open_id=sender,
                    text=(
                        "您当前不在专题调研发起白名单内，"
                        "请联系管理员在系统设置页添加您的 open_id。"
                    ),
                )
            )
            tasks.add(t)
            t.add_done_callback(tasks.discard)
        return InternalFeishuMessageResponse(status="ignored_unauthorized")

    # 4. Dispatch ReAct clarifier asynchronously (or synchronously when wait=true in tests)
    if body.wait:
        outcome = await clarifier.handle_message(
            chat_id=body.chat_id,
            chat_type=body.chat_type,
            user_open_id=sender,
            text=body.text,
            wait_run=False,
        )
        return InternalFeishuMessageResponse(
            status="accepted",
            detail=str(outcome.get("outcome") or ""),
        )

    tasks = request.app.state.bg_tasks
    task = asyncio.create_task(
        _run_clarifier_safe(
            clarifier,
            notifier,
            chat_id=body.chat_id,
            chat_type=body.chat_type,
            sender_open_id=sender,
            text=body.text,
        )
    )
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return InternalFeishuMessageResponse(status="accepted")


@router.post("/card-action")
async def inbound_feishu_card_action(
    body: InternalFeishuCardActionRequest,
    request: Request,
    store: StoreDep,
    feishu_store: FeishuStoreDep,
    wiki: WikiDep,
) -> dict[str, Any]:
    """Strictly synchronous <2.5s DB transition; NEVER calls LLM or external HTTP here."""
    if feishu_store is None:
        raise ConfigError("Feishu store is not initialized.")

    env = request.app.state.settings
    reviewer = env.feishu_reviewer_open_id.strip()
    operator = body.operator_open_id.strip()
    if not reviewer or not hmac.compare_digest(operator.encode("utf-8"), reviewer.encode("utf-8")):
        return wrap_callback_response(
            toast_type="error",
            toast_content="仅指定飞书审核人可执行发布或驳回操作",
        )

    is_new = await feishu_store.record_inbound_event(
        source="feishu_card", event_key=body.event_id.strip()
    )
    if not is_new:
        return wrap_callback_response(
            toast_type="info",
            toast_content="该操作已处理，请勿重复点击",
        )

    actor = Actor(actor_type="feishu", actor_id=operator)

    try:
        if body.action == "publish":
            report = await store.publish_report(
                body.report_id,
                expected_version=body.draft_version,
                actor=actor,
            )
            # Offload Wiki compilation asynchronously (3-second red line!)
            if wiki is not None:
                _schedule_wiki_sync(request, wiki, report.id)
            card = build_published_card(report=report, public_base_url=env.public_base_url)
            return wrap_callback_response(
                toast_type="success",
                toast_content=f"已正式发布 v{report.published_version}！",
                card=card,
            )

        # action == "reject"
        report = await store.reject_report(
            body.report_id,
            note=body.note.strip() or "飞书审校卡片标记暂不发布",
            expected_version=body.draft_version,
            actor=actor,
        )
        card = build_rejected_card(report=report, public_base_url=env.public_base_url)
        return wrap_callback_response(
            toast_type="info",
            toast_content="已标记为暂不发布（草稿已保留）",
            card=card,
        )
    except ConflictError:
        # SKELETON §8 #3: draft version changed on Web UI after card was sent
        return wrap_callback_response(
            toast_type="warning",
            toast_content="草稿已在网页端修改，请打开网页审校页确认后再操作",
        )
    except NotFoundError:
        return wrap_callback_response(
            toast_type="error",
            toast_content="未找到对应的报告记录",
        )
