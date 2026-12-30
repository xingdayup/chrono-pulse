"""Unit tests for Step 7: Feishu internal routes, Card JSON 2.0, and ReAct clarifier."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, TypeVar

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.clock import utc_now
from app.core.config import EnvSettings
from app.db.enums import ReportStatus, RunType, SessionState
from app.engine.clarifier import ClarifierService
from app.engine.runner import Runner
from app.feishu.cards import build_review_card
from app.feishu.store import FeishuSessionRecord
from app.llm.usage import Usage, estimate_cost_usd
from app.main import create_app
from app.schemas.llm_io import ClarifyDecisionOutput
from app.services.notifier import NotifierService
from tests.fakes import (
    FakeLLMClient,
    FakeSearcher,
    InMemoryPortalStore,
    InMemoryRunRepository,
    build_fake_html_fetcher,
)

T = TypeVar("T", bound=BaseModel)

ADMIN_PWD = "jiumai-feishu-test-password-2026"
SESSION_SECRET = "s" * 40
INTERNAL_TOKEN = "internal-feishu-shared-secret-token"
REVIEWER_ID = "ou_reviewer_001"
INITIATOR_ID = "ou_initiator_002"


@dataclass
class FakeGatewayClient:
    sent_texts: list[dict[str, Any]] = field(default_factory=list)
    sent_cards: list[dict[str, Any]] = field(default_factory=list)
    updated_cards: list[dict[str, Any]] = field(default_factory=list)
    _msg_seq: int = 1

    async def send_text(
        self, *, receive_id_type: str, receive_id: str, text: str
    ) -> str | None:
        mid = f"om_text_{self._msg_seq}"
        self._msg_seq += 1
        self.sent_texts.append(
            {"receive_id_type": receive_id_type, "receive_id": receive_id, "text": text}
        )
        return mid

    async def send_card(
        self, *, receive_id_type: str, receive_id: str, card: dict[str, Any]
    ) -> str | None:
        mid = f"om_card_{self._msg_seq}"
        self._msg_seq += 1
        self.sent_cards.append(
            {
                "message_id": mid,
                "receive_id_type": receive_id_type,
                "receive_id": receive_id,
                "card": card,
            }
        )
        return mid

    async def update_card(self, *, message_id: str, card: dict[str, Any]) -> bool:
        self.updated_cards.append({"message_id": message_id, "card": card})
        return True


class InMemoryFeishuStore:
    def __init__(self) -> None:
        self.events: set[tuple[str, str]] = set()
        self.sessions: dict[int, FeishuSessionRecord] = {}
        self.report_msg_ids: dict[int, str] = {}
        self.run_contexts: dict[int, dict[str, Any]] = {}
        self._sid = 1

    async def record_inbound_event(self, *, source: str, event_key: str) -> bool:
        key = (source, event_key)
        if key in self.events:
            return False
        self.events.add(key)
        return True

    async def get_active_session(
        self, *, chat_id: str, user_open_id: str
    ) -> FeishuSessionRecord | None:
        now = utc_now()
        matches = [
            s
            for s in sorted(self.sessions.values(), key=lambda x: x.id, reverse=True)
            if s.chat_id == chat_id
            and s.user_open_id == user_open_id
            and s.state == SessionState.CLARIFYING.value
        ]
        active = None
        for s in matches:
            if s.expires_at <= now or active is not None:
                s.state = SessionState.EXPIRED.value
            else:
                active = s
        return active

    async def expire_session(self, session_id: int) -> None:
        if session_id in self.sessions:
            self.sessions[session_id].state = SessionState.EXPIRED.value

    async def create_session(
        self,
        *,
        chat_id: str,
        chat_type: str,
        user_open_id: str,
        turns_json: list[dict[str, Any]],
        presearch_json: list[dict[str, Any]],
        ttl_minutes: int,
    ) -> FeishuSessionRecord:
        rec = FeishuSessionRecord(
            id=self._sid,
            chat_id=chat_id,
            chat_type=chat_type,
            user_open_id=user_open_id,
            state=SessionState.CLARIFYING.value,
            turns_json=list(turns_json),
            presearch_json=list(presearch_json),
            round_count=0,
            run_id=None,
            expires_at=utc_now() + timedelta(minutes=ttl_minutes),
        )
        self.sessions[self._sid] = rec
        self._sid += 1
        return rec

    async def update_session(
        self,
        session_id: int,
        *,
        turns_json: list[dict[str, Any]],
        presearch_json: list[dict[str, Any]],
        round_count: int,
        ttl_minutes: int,
    ) -> FeishuSessionRecord:
        rec = self.sessions[session_id]
        rec.turns_json = list(turns_json)
        rec.presearch_json = list(presearch_json)
        rec.round_count = round_count
        rec.expires_at = utc_now() + timedelta(minutes=ttl_minutes)
        return rec

    async def mark_session_dispatched(self, session_id: int, *, run_id: int) -> None:
        rec = self.sessions[session_id]
        rec.state = SessionState.DISPATCHED.value
        rec.run_id = run_id

    async def set_report_feishu_message_id(self, report_id: int, message_id: str) -> None:
        self.report_msg_ids[report_id] = message_id

    async def get_report_feishu_message_id(self, report_id: int) -> str | None:
        return self.report_msg_ids.get(report_id)

    async def get_run_feishu_context(self, run_id: int) -> dict[str, Any] | None:
        return self.run_contexts.get(run_id)


class ScriptedClarifyLLM(FakeLLMClient):
    def __init__(self, decisions: list[ClarifyDecisionOutput]) -> None:
        super().__init__()
        self._decisions = list(decisions)

    async def complete_json(
        self, model: str, messages: list[dict[str, str]], schema: type[T]
    ) -> tuple[T, Usage]:
        if schema is ClarifyDecisionOutput:
            usage = Usage(model, 150, 80, 12, estimate_cost_usd(model, 150, 80))
            return self._decisions.pop(0), usage  # type: ignore[return-value]
        return await super().complete_json(model, messages, schema)


def _build_feishu_app(
    tmp_path: Path, decisions: list[ClarifyDecisionOutput]
) -> tuple[TestClient, InMemoryRunRepository, InMemoryFeishuStore, FakeGatewayClient]:
    repo = InMemoryRunRepository()
    portal_store = InMemoryPortalStore(repo)
    feishu_store = InMemoryFeishuStore()
    gateway = FakeGatewayClient()
    llm = ScriptedClarifyLLM(decisions)
    searcher = FakeSearcher()
    env = EnvSettings(
        _env_file=None,
        artifact_dir=tmp_path / "artifacts",
        public_base_url="https://jiumai.example.com",
        admin_password=ADMIN_PWD,
        admin_session_secret=SESSION_SECRET,
        feishu_reviewer_open_id=REVIEWER_ID,
        feishu_allowed_open_ids=INITIATOR_ID,
        internal_gateway_token=INTERNAL_TOKEN,
    )
    notifier = NotifierService(env=env, gateway=gateway, feishu_store=feishu_store)

    async def _on_ready(run_id: int, report_id: int) -> None:
        rep = await portal_store.get_admin_report(report_id)
        await notifier.notify_run_ready(report=rep, run_id=run_id)

    runner = Runner(
        repo=repo,
        searcher=searcher,
        llm=llm,
        fetcher=build_fake_html_fetcher(),
        on_run_ready=_on_ready,
        retry_base_delay_s=0.0,
    )
    bg_tasks: set[asyncio.Task] = set()
    clarifier = ClarifierService(
        env=env,
        portal_store=portal_store,
        feishu_store=feishu_store,
        searcher=searcher,
        llm=llm,
        runner=runner,
        notifier=notifier,
        bg_tasks=bg_tasks,
    )
    app = create_app(
        env,
        portal_store=portal_store,
        runner=runner,
        feishu_store=feishu_store,
        gateway_client=gateway,
        clarifier=clarifier,
        enable_scheduler=False,
    )
    return TestClient(app), repo, feishu_store, gateway


def test_internal_feishu_auth_dedup_group_mention_and_react_clarifier(tmp_path: Path) -> None:
    decisions = [
        # Turn 1: ambiguous prompt -> asks 1 concise clarifying question
        ClarifyDecisionOutput(
            ready=False,
            topic="医疗AI会议专题",
            question="待确认具体会议",
            clarifying_question=(
                "请问您想聚焦哪一场医疗AI大会（如 2026 WAIC 医疗论坛或 AIMS 2026）？"
            ),
        ),
        # Turn 2: user replies "直接开始" -> force_ready converges & dispatches
        ClarifyDecisionOutput(
            ready=True,
            topic="2026 WAIC 医疗健康论坛专题五情调研",
            question="分析 2026 WAIC 医疗健康论坛核心发布对健康AI与华润三九的影响。",
            window_start=date(2026, 11, 1),
            window_end=date(2026, 11, 30),
        ),
    ]
    client, repo, fstore, gateway = _build_feishu_app(tmp_path, decisions)
    internal_hdrs = {"X-Internal-Token": INTERNAL_TOKEN}

    with client:
        # 1. Missing/wrong internal token rejected
        assert (
            client.post(
                "/api/internal/feishu/message",
                json={
                    "message_id": "m0",
                    "chat_id": "oc_1",
                    "sender_open_id": INITIATOR_ID,
                    "text": "hi",
                },
            ).status_code
            == 401
        )

        # 2. Group message without @bot ignored
        g_ign = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_grp_1",
                "chat_id": "oc_grp",
                "chat_type": "group",
                "sender_open_id": INITIATOR_ID,
                "text": "随便聊聊",
                "mentioned_bot": False,
            },
        )
        assert g_ign.status_code == 202
        assert g_ign.json()["status"] == "ignored_not_mentioned"

        # 3. Unauthorized sender ignored
        unauth = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_unauth",
                "chat_id": "oc_stranger",
                "chat_type": "group",
                "sender_open_id": "ou_stranger",
                "text": "调研一下",
                "mentioned_bot": True,
            },
        )
        assert unauth.status_code == 202
        assert unauth.json()["status"] == "ignored_unauthorized"

        # 4. Turn 1: ambiguous message -> clarifying question sent with "直接开始" hint
        t1 = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_turn1",
                "chat_id": "oc_p2p_1",
                "chat_type": "p2p",
                "sender_open_id": INITIATOR_ID,
                "text": "调研一下最近那个医疗AI会",
                "wait": True,
            },
        )
        assert t1.status_code == 202
        assert t1.json()["detail"] == "clarifying"
        assert len(gateway.sent_texts) == 1
        assert "直接开始" in gateway.sent_texts[0]["text"]
        assert fstore.sessions[1].round_count == 1

        # 5. Duplicate message_id deduplicated immediately
        dup = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_turn1",
                "chat_id": "oc_p2p_1",
                "chat_type": "p2p",
                "sender_open_id": INITIATOR_ID,
                "text": "调研一下最近那个医疗AI会",
                "wait": True,
            },
        )
        assert dup.json()["status"] == "duplicate"

        # 6. Turn 2: "直接开始" -> creates SPECIAL run & sends Card JSON 2.0 accepted card
        t2 = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_turn2",
                "chat_id": "oc_p2p_1",
                "chat_type": "p2p",
                "sender_open_id": INITIATOR_ID,
                "text": "直接开始",
                "wait": True,
            },
        )
        assert t2.status_code == 202
        assert t2.json()["detail"] == "dispatched"
        assert fstore.sessions[1].state == SessionState.DISPATCHED.value
        assert len(repo.runs) == 1
        run = next(iter(repo.runs.values()))
        assert run.run_type == RunType.SPECIAL.value
        assert re.match(r"^special-\d{8}-[0-9a-f]{6}$", run.slug)

        # Verify accepted card is valid Card JSON 2.0
        assert len(gateway.sent_cards) >= 1
        accepted_card = gateway.sent_cards[0]["card"]
        assert accepted_card["schema"] == "2.0"
        assert accepted_card["config"]["update_multi"] is True
        assert "body" in accepted_card


def test_feishu_card_action_reviewer_guard_version_conflict_and_web_sync(tmp_path: Path) -> None:
    client, repo, fstore, gateway = _build_feishu_app(tmp_path, [])
    internal_hdrs = {"X-Internal-Token": INTERNAL_TOKEN}

    with client:
        # Run a monthly report to READY_FOR_REVIEW (automatically sends review card!)
        login = client.post("/api/admin/auth/login", json={"password": ADMIN_PWD})
        admin_hdrs = {"Authorization": f"Bearer {login.json()['token']}"}
        r = client.post(
            "/api/admin/runs/monthly",
            json={"month": "2026-11", "wait": True},
            headers=admin_hdrs,
        )
        assert r.status_code == 200
        report_id = r.json()["run"]["report_id"]

        # Verify review card was sent to REVIEWER_ID and stored message_id
        assert len(gateway.sent_cards) == 1
        assert gateway.sent_cards[0]["receive_id"] == REVIEWER_ID
        review_card = gateway.sent_cards[0]["card"]
        assert review_card["schema"] == "2.0"
        assert fstore.report_msg_ids[report_id] == gateway.sent_cards[0]["message_id"]

        # Verify review card uses Card JSON 2.0 `behaviors` on buttons
        buttons = [el for el in review_card["body"]["elements"] if el.get("tag") == "button"]
        assert len(buttons) == 3
        assert all("behaviors" in b for b in buttons)

        # 1. Non-reviewer clicking publish is denied (no publish!)
        denied = client.post(
            "/api/internal/feishu/card-action",
            headers=internal_hdrs,
            json={
                "event_id": "evt_non_reviewer",
                "operator_open_id": INITIATOR_ID,
                "action": "publish",
                "report_id": report_id,
                "draft_version": 1,
            },
        )
        assert denied.status_code == 200
        assert denied.json()["toast"]["type"] == "error"
        assert repo.reports[report_id].status == ReportStatus.READY_FOR_REVIEW.value

        # 2. Edit draft on Web UI (draft_version becomes 2) -> stale card click gets warning toast
        edit = client.put(
            f"/api/admin/reports/{report_id}/draft",
            headers=admin_hdrs,
            json={"markdown": "# 网页修改后的草稿 v2", "expected_version": 1},
        )
        assert edit.status_code == 200
        assert edit.json()["draft_version"] == 2

        stale_click = client.post(
            "/api/internal/feishu/card-action",
            headers=internal_hdrs,
            json={
                "event_id": "evt_stale_v1",
                "operator_open_id": REVIEWER_ID,
                "action": "publish",
                "report_id": report_id,
                "draft_version": 1,
            },
        )
        assert stale_click.status_code == 200
        assert stale_click.json()["toast"]["type"] == "warning"
        assert "网页" in stale_click.json()["toast"]["content"]
        assert repo.reports[report_id].status == ReportStatus.READY_FOR_REVIEW.value

        # 3. Reviewer clicks publish with matching draft_version=2 -> publishes + Card JSON 2.0 raw!
        ok_click = client.post(
            "/api/internal/feishu/card-action",
            headers=internal_hdrs,
            json={
                "event_id": "evt_pub_v2",
                "operator_open_id": REVIEWER_ID,
                "action": "publish",
                "report_id": report_id,
                "draft_version": 2,
            },
        )
        assert ok_click.status_code == 200
        body = ok_click.json()
        assert body["toast"]["type"] == "success"
        assert body["card"]["type"] == "raw"
        assert body["card"]["data"]["schema"] == "2.0"
        assert body["card"]["data"]["header"]["template"] == "green"
        assert repo.reports[report_id].status == ReportStatus.PUBLISHED.value

        # Public portal immediately serves published report!
        pub = client.get("/api/public/reports/monthly-2026-11")
        assert pub.status_code == 200
        assert pub.json()["markdown"] == "# 网页修改后的草稿 v2"

        # 4. Duplicate card event_id returns idempotent info toast
        dup_click = client.post(
            "/api/internal/feishu/card-action",
            headers=internal_hdrs,
            json={
                "event_id": "evt_pub_v2",
                "operator_open_id": REVIEWER_ID,
                "action": "publish",
                "report_id": report_id,
                "draft_version": 2,
            },
        )
        assert dup_click.json()["toast"]["type"] == "info"

        # 5. Web UI reject syncs the original Feishu card in-place via gateway /update-card
        web_rej = client.post(
            f"/api/admin/reports/{report_id}/reject",
            headers=admin_hdrs,
            json={"note": "撤回修订", "expected_version": 2},
        )
        assert web_rej.status_code == 200
        assert len(gateway.updated_cards) == 1
        assert gateway.updated_cards[0]["message_id"] == fstore.report_msg_ids[report_id]
        assert gateway.updated_cards[0]["card"]["header"]["template"] == "red"


def test_build_review_card_handles_quiet_perspectives_cleanly() -> None:
    from app.schemas.api import ReportAdminDetailDTO

    rep = ReportAdminDetailDTO(
        id=7,
        run_id=7,
        slug="monthly-2026-12",
        status="READY_FOR_REVIEW",
        title="2026年12月月报",
        summary="核心摘要",
        draft_markdown="# test",
        draft_version=1,
        published_markdown=None,
        published_version=0,
        published_at=None,
        review_note=None,
        wiki_sync_status="NOT_APPLICABLE",
        findings=[],
        evidences=[],
    )
    card = build_review_card(report=rep, public_base_url="http://localhost:3000")
    assert card["schema"] == "2.0"
    assert "未监测到公开重大变化" in card["body"]["elements"][0]["content"]


def test_special_run_type_specializes_plan_and_synthesis_prompts() -> None:
    from app.llm.prompts import build_plan_messages, build_synthesis_messages

    plan_msgs = build_plan_messages(
        topic="2026 WAIC 医疗健康论坛专题调研",
        question="分析 WAIC 医疗健康论坛的核心发布",
        window_start=date(2026, 7, 1),
        window_end=date(2026, 8, 15),
        competitors=["讯飞医疗"],
        run_type="SPECIAL",
    )
    assert "专题模式强约束" in plan_msgs[0]["content"]

    syn_special = build_synthesis_messages(
        topic="2026 WAIC 医疗健康论坛专题调研",
        window_start=date(2026, 7, 1),
        window_end=date(2026, 8, 15),
        findings_by_perspective={"POLITICS": []},
        no_major_changes_perspectives=["COMPANY"],
        numbered_refs=[],
        run_type="SPECIAL",
    )
    assert "专题维度研判" in syn_special[0]["content"]
    assert "本月趋势解读" not in syn_special[0]["content"]
    assert "围绕本专题在公开信源中未监测到直接关联的重大披露" in syn_special[0]["content"]

    syn_monthly = build_synthesis_messages(
        topic="2026-11 月报",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        findings_by_perspective={"POLITICS": []},
        no_major_changes_perspectives=[],
        numbered_refs=[],
        run_type="MONTHLY",
    )
    assert "本月趋势解读" in syn_monthly[0]["content"]


def test_feishu_greeting_shortcut_and_error_reply_fallback(tmp_path: Path) -> None:
    from app.core.errors import StepExecutionError

    client, _, fstore, gateway = _build_feishu_app(tmp_path, [])
    internal_hdrs = {"X-Internal-Token": INTERNAL_TOKEN}

    with client:
        # 1. Greeting replies immediately without creating a session or hitting LLM
        resp = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_greet_1",
                "chat_id": "oc_p2p_greet",
                "chat_type": "p2p",
                "sender_open_id": REVIEWER_ID,
                "text": "你是谁",
                "wait": True,
            },
        )
        assert resp.status_code == 202
        assert resp.json()["detail"] == "greeting"
        assert len(fstore.sessions) == 0
        assert len(gateway.sent_texts) == 1
        assert "九脉" in gateway.sent_texts[0]["text"]

        # 2. If LLM raises in background path, user receives visible error reply & session expires
        class _BoomLLM(FakeLLMClient):
            async def complete_json(self, model, messages, schema):
                raise StepExecutionError("UPSTREAM_TIMEOUT", "DeepSeek transport error")

        client.app.state.clarifier._llm = _BoomLLM()  # type: ignore[attr-defined]
        err_resp = client.post(
            "/api/internal/feishu/message",
            headers=internal_hdrs,
            json={
                "message_id": "m_err_1",
                "chat_id": "oc_p2p_err",
                "chat_type": "p2p",
                "sender_open_id": REVIEWER_ID,
                "text": "调研2026数字疗法出海趋势",
                "wait": False,
            },
        )
        assert err_resp.status_code == 202

    # Background task completed before TestClient exit: session expired + user notified
    assert len(fstore.sessions) == 1
    assert next(iter(fstore.sessions.values())).state == SessionState.EXPIRED.value
    assert any("暂时失败" in m["text"] for m in gateway.sent_texts)


def test_clarify_decision_schema_allows_empty_fields_when_not_ready() -> None:
    raw = (
        '{"ready": false, "topic": "", "question": null, '
        '"window_start": "", "window_end": null, '
        '"clarifying_question": "请问您想调研哪一场医疗AI会议？", "reason": "ambiguous"}'
    )
    parsed = ClarifyDecisionOutput.model_validate_json(raw)
    assert parsed.ready is False
    assert parsed.topic == ""
    assert parsed.question == ""
    assert parsed.window_start is None
    assert parsed.clarifying_question == "请问您想调研哪一场医疗AI会议？"


def test_feishu_cards_populate_all_platform_urls_and_https_footer() -> None:
    from app.schemas.api import ReportAdminDetailDTO

    rep = ReportAdminDetailDTO(
        id=12,
        run_id=12,
        slug="monthly-2026-12",
        status="READY_FOR_REVIEW",
        title="2026年12月月报",
        summary="核心摘要",
        draft_markdown="# test",
        draft_version=1,
        published_markdown=None,
        published_version=0,
        published_at=None,
        review_note=None,
        wiki_sync_status="NOT_APPLICABLE",
        findings=[],
        evidences=[],
    )
    https_card = build_review_card(report=rep, public_base_url="https://intel.example.com/")
    open_btns = [
        el
        for el in https_card["body"]["elements"]
        if el.get("tag") == "button" and el["behaviors"][0]["type"] == "open_url"
    ]
    assert len(open_btns) == 1
    beh = open_btns[0]["behaviors"][0]
    expected_url = "https://intel.example.com/review/12"
    assert beh["default_url"] == expected_url
    assert beh["pc_url"] == expected_url
    assert beh["ios_url"] == expected_url
    assert beh["android_url"] == expected_url
    assert expected_url in https_card["body"]["elements"][0]["content"]
    assert "本机地址" not in https_card["body"]["elements"][0]["content"]

    local_card = build_review_card(report=rep, public_base_url="http://localhost:3000")
    assert "本机地址" in local_card["body"]["elements"][0]["content"]
