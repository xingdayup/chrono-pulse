"""Restrained 1-2 round ReAct clarifier for Feishu SPECIAL conference/event research requests."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.clock import utc_now
from app.core.config import EnvSettings
from app.engine.runner import Runner
from app.feishu.store import FeishuStore
from app.llm.deepseek import LLMClient
from app.retrieval.search_tavily import Searcher, SearchQuery
from app.schemas.llm_io import ClarifyDecisionOutput
from app.services.notifier import NotifierService
from app.services.portal_store import PortalStore

logger = logging.getLogger(__name__)

_BYPASS_RE = re.compile(
    r"^\s*(直接开始|直接跑|立即开始|开始吧?|按默认|不用问了?|go|start|run)\s*[!！。.]*$",
    re.IGNORECASE,
)
_RESET_RE = re.compile(r"^\s*(新专题|重新开始|换个主题|重置)\s*[:：]?", re.IGNORECASE)
_GREETING_RE = re.compile(
    r"^\s*(你是谁|你好|您好|哈喽|嗨|在吗|在不在|介绍一下|自我介绍|帮助|怎么用|使用说明|"
    r"你能干什么|你能做什么|你可以做什么|你可以干什么|有什么功能|功能介绍|hi|hello|help)"
    r"\s*[?？!！。.~～]*$",
    re.IGNORECASE,
)

_GREETING_REPLY = (
    "你好！我是【九脉（JiuMai）健康 AI 五情情报助手】（华润三九公开对标视角）。\n\n"
    "直接发给我你想调研的会议、政策或行业事件，我会自动按政情、行情、竞情、客情、我情五个维度完成公开情报专题调研，并把审校卡片推给你一键发布：\n"
    "• 示例 1：调研一下 2026 年国家医保局 AI 医疗收费目录进展\n"
    "• 示例 2：帮我专题调研 2026 WAIC 世界人工智能大会医疗健康 AI 论坛\n\n"
    "（多轮澄清中回复「直接开始」可立即按默认档期开跑，回复「重新开始」可切换新专题）"
)


def is_bypass_command(text: str) -> bool:
    return bool(_BYPASS_RE.match(text.strip()))


def build_clarify_messages(
    *,
    today: date,
    turns: list[dict[str, Any]],
    presearch_hits: list[dict[str, Any]],
    round_count: int,
    max_rounds: int,
    force_ready: bool,
) -> list[dict[str, str]]:
    default_start = (today - timedelta(days=30)).isoformat()
    sys_msg = (
        "你是健康AI五情情报顾问（华润三九视角）的【专题调研 ReAct 意图澄清器】。\n"
        "你的职责是克制、高效地判断用户提出的会议或行业事件调研请求是否信息充分：\n"
        "1. 结合轻量预检索结果 `presearch_hits` 判断该会议/事件是否存在、时间窗与主体是否明确。\n"
        "2. **克制原则（不烦人）**：只要主题清晰且时间窗可合理推断"
        "（明确提到会议名、政策名、厂商或具体事件），"
        "直接设 `ready = true`，不要多此一举反问！\n"
        "3. 只有当输入高度模糊或存在明显实体/时间歧义（例如仅说“调研一下最近那个AI会”），"
        "且 `round_count < max_rounds` 且 `force_ready == false` 时，才设 `ready = false`，"
        "并用 1 条极简聚焦反问（最多 1~2 个问题）向用户确认。\n"
        "4. 若 `force_ready == true` 或 `round_count >= max_rounds`，**必须**设 `ready = true`，"
        f"按默认时间窗（{default_start} 至 {today.isoformat()}）收敛专题标题与五情研究问题。\n"
        "5. `window_start`/`window_end` 用 YYYY-MM-DD 格式且 `window_start <= window_end`："
        "若 `presearch_hits` 显示该会议或事件发生在某一明确历史档期（如某年7月召开的峰会），"
        "请将时间窗设为覆盖该事件前后约 15~30 天的真实档期，避免机械套用近30天默认窗口。\n"
        '仅输出严格JSON：{"ready": bool, "topic": str, "question": str, '
        '"window_start": "YYYY-MM-DD"|null, "window_end": "YYYY-MM-DD"|null, '
        '"clarifying_question": str|null, "reason": str}。'
    )
    payload = {
        "today": today.isoformat(),
        "default_window": [default_start, today.isoformat()],
        "round_count": round_count,
        "max_rounds": max_rounds,
        "force_ready": force_ready,
        "conversation_turns": turns,
        "presearch_hits": presearch_hits,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


class ClarifierService:
    """Handles Feishu SPECIAL research dialogue: presearch -> decide -> clarify or launch."""

    def __init__(
        self,
        *,
        env: EnvSettings,
        portal_store: PortalStore,
        feishu_store: FeishuStore,
        searcher: Searcher,
        llm: LLMClient,
        runner: Runner,
        notifier: NotifierService,
        bg_tasks: set[asyncio.Task] | None = None,
    ) -> None:
        self._env = env
        self._portal_store = portal_store
        self._feishu_store = feishu_store
        self._searcher = searcher
        self._llm = llm
        self._runner = runner
        self._notifier = notifier
        self._bg_tasks = bg_tasks if bg_tasks is not None else set()

    async def handle_message(
        self,
        *,
        chat_id: str,
        chat_type: str,
        user_open_id: str,
        text: str,
        wait_run: bool = False,
    ) -> dict[str, Any]:
        """Process one user message through session lookup, presearch, and ReAct decision."""
        cleaned = text.strip()
        if not cleaned:
            return {"outcome": "empty"}

        eff = await self._portal_store.load_effective_config(self._env)
        ttl_min = eff.clarifier.session_ttl_minutes
        max_rounds = eff.clarifier.max_rounds
        now_iso = utc_now().isoformat()
        tz = ZoneInfo(eff.schedule.timezone)
        today = utc_now().astimezone(tz).date()

        session = await self._feishu_store.get_active_session(
            chat_id=chat_id, user_open_id=user_open_id
        )

        # Explicit reset keyword starts a fresh session (SKELETON §8 #8)
        if session is not None and _RESET_RE.match(cleaned):
            await self._feishu_store.expire_session(session.id)
            cleaned = _RESET_RE.sub("", cleaned).strip()
            session = None
            if not cleaned:
                await self._notifier.send_reply_text(
                    chat_id=chat_id,
                    chat_type=chat_type,
                    user_open_id=user_open_id,
                    text="已重置当前澄清会话，请直接发送您想调研的健康 AI 会议或行业事件。",
                )
                return {"outcome": "reset"}

        if session is None and _GREETING_RE.match(cleaned):
            await self._notifier.send_reply_text(
                chat_id=chat_id,
                chat_type=chat_type,
                user_open_id=user_open_id,
                text=_GREETING_REPLY,
            )
            return {"outcome": "greeting"}

        bypass = is_bypass_command(cleaned)
        if bypass and session is None:
            await self._notifier.send_reply_text(
                chat_id=chat_id,
                chat_type=chat_type,
                user_open_id=user_open_id,
                text="请先说明您想调研的会议、政策或行业事件名称，我再为您启动专题五情调研。",
            )
            return {"outcome": "need_topic"}

        # Append turn & run 1 lightweight pre-search round if not already cached
        created_now = False
        if session is None:
            turns: list[dict[str, Any]] = [{"role": "user", "text": cleaned, "at": now_iso}]
            presearch_hits = await self._presearch(cleaned)
            session = await self._feishu_store.create_session(
                chat_id=chat_id,
                chat_type=chat_type,
                user_open_id=user_open_id,
                turns_json=turns,
                presearch_json=presearch_hits,
                ttl_minutes=ttl_min,
            )
            created_now = True
        else:
            turns = [*session.turns_json, {"role": "user", "text": cleaned, "at": now_iso}]
            presearch_hits = list(session.presearch_json)
            if not bypass and len(presearch_hits) == 0:
                combined_q = " ".join(
                    t["text"] for t in turns if t.get("role") == "user"
                )[:200]
                presearch_hits = await self._presearch(combined_q)

        force_ready = bypass or (session.round_count >= max_rounds)
        msgs = build_clarify_messages(
            today=today,
            turns=turns,
            presearch_hits=presearch_hits,
            round_count=session.round_count,
            max_rounds=max_rounds,
            force_ready=force_ready,
        )
        try:
            decision, _ = await self._llm.complete_json(
                eff.llm.fast_model, msgs, ClarifyDecisionOutput
            )
        except Exception:
            if created_now:
                await self._feishu_store.expire_session(session.id)
            raise

        should_dispatch = (
            decision.ready or force_ready or not (decision.clarifying_question or "").strip()
        )

        if not should_dispatch:
            question_text = (decision.clarifying_question or "").strip()
            reply = (
                f"{question_text}\n\n"
                "（直接回复补充细节，或回复「直接开始」按默认近 30 天五情全景立即开跑）"
            )
            next_turns = [
                *turns,
                {"role": "assistant", "text": question_text, "at": utc_now().isoformat()},
            ]
            await self._feishu_store.update_session(
                session.id,
                turns_json=next_turns,
                presearch_json=presearch_hits,
                round_count=session.round_count + 1,
                ttl_minutes=ttl_min,
            )
            await self._notifier.send_reply_text(
                chat_id=chat_id,
                chat_type=chat_type,
                user_open_id=user_open_id,
                text=reply,
            )
            return {
                "outcome": "clarifying",
                "session_id": session.id,
                "round_count": session.round_count + 1,
                "question": question_text,
            }

        # Dispatch SPECIAL research run
        win_end = decision.window_end or today
        win_start = decision.window_start or (win_end - timedelta(days=30))
        if win_start > win_end:
            win_start, win_end = win_end - timedelta(days=30), win_end

        fallback_topic = (
            " ".join(t["text"] for t in turns if t.get("role") == "user")[:180].strip()
            or "健康AI专题调研"
        )
        final_topic = decision.topic.strip() or fallback_topic
        final_question = (
            decision.question.strip()
            or f"围绕「{final_topic}」开展健康AI五情公开情报专题调研并评估对华润三九的启示。"
        )

        feishu_ctx = {
            "chat_id": chat_id,
            "chat_type": chat_type,
            "initiator_open_id": user_open_id,
            "session_id": session.id,
        }
        run_detail = await self._portal_store.create_special_run(
            topic=final_topic,
            question=final_question,
            window_start=win_start,
            window_end=win_end,
            config_snapshot=eff.model_dump(mode="json"),
            feishu_context=feishu_ctx,
        )
        await self._feishu_store.mark_session_dispatched(session.id, run_id=run_detail.id)
        await self._notifier.send_accepted_card(
            chat_id=chat_id,
            chat_type=chat_type,
            user_open_id=user_open_id,
            run=run_detail,
        )

        if wait_run:
            await self._runner.start(run_detail.id)
        else:
            task = asyncio.create_task(self._runner.start(run_detail.id))
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)

        return {
            "outcome": "dispatched",
            "session_id": session.id,
            "run_id": run_detail.id,
            "slug": run_detail.slug,
            "topic": run_detail.topic,
        }

    async def _presearch(self, query_text: str) -> list[dict[str, Any]]:
        """1-round lightweight search to verify conference/event existence & dates."""
        try:
            hits = await self._searcher.search(
                SearchQuery(query=f"{query_text[:120]} 健康AI 医疗AI", max_results=4),
                channel="OPEN",
            )
            return [
                {"title": h.title[:120], "url": h.url, "snippet": (h.snippet or "")[:180]}
                for h in hits[:4]
            ]
        except Exception as exc:
            logger.info("Clarifier lightweight presearch skipped: %s: %s", type(exc).__name__, exc)
            return []
