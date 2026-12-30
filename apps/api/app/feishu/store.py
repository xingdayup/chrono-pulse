"""Persistence repository for Feishu inbound event deduplication and clarification sessions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import utc_now
from app.db.enums import SessionState
from app.db.models import FeishuSession, InboundEvent, Report, ResearchRun


@dataclass(slots=True)
class FeishuSessionRecord:
    id: int
    chat_id: str
    chat_type: str
    user_open_id: str
    state: str
    turns_json: list[dict[str, Any]] = field(default_factory=list)
    presearch_json: list[dict[str, Any]] = field(default_factory=list)
    round_count: int = 0
    run_id: int | None = None
    expires_at: datetime = field(default_factory=utc_now)


class FeishuStore(Protocol):
    async def record_inbound_event(self, *, source: str, event_key: str) -> bool: ...
    async def get_active_session(
        self, *, chat_id: str, user_open_id: str
    ) -> FeishuSessionRecord | None: ...
    async def expire_session(self, session_id: int) -> None: ...
    async def create_session(
        self,
        *,
        chat_id: str,
        chat_type: str,
        user_open_id: str,
        turns_json: list[dict[str, Any]],
        presearch_json: list[dict[str, Any]],
        ttl_minutes: int,
    ) -> FeishuSessionRecord: ...
    async def update_session(
        self,
        session_id: int,
        *,
        turns_json: list[dict[str, Any]],
        presearch_json: list[dict[str, Any]],
        round_count: int,
        ttl_minutes: int,
    ) -> FeishuSessionRecord: ...
    async def mark_session_dispatched(self, session_id: int, *, run_id: int) -> None: ...
    async def set_report_feishu_message_id(self, report_id: int, message_id: str) -> None: ...
    async def get_report_feishu_message_id(self, report_id: int) -> str | None: ...
    async def get_run_feishu_context(self, run_id: int) -> dict[str, Any] | None: ...


class PostgresFeishuStore:
    """Async PostgreSQL implementation of inbound dedup & clarification session tracking."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    @staticmethod
    def _to_record(row: FeishuSession) -> FeishuSessionRecord:
        return FeishuSessionRecord(
            id=row.id,
            chat_id=row.chat_id,
            chat_type=row.chat_type,
            user_open_id=row.user_open_id,
            state=row.state,
            turns_json=list(row.turns_json or []),
            presearch_json=list(row.presearch_json or []),
            round_count=row.round_count,
            run_id=row.run_id,
            expires_at=row.expires_at,
        )

    async def record_inbound_event(self, *, source: str, event_key: str) -> bool:
        """Atomically record `(source, event_key)`. Returns True if new, False if duplicate."""
        clean_key = event_key.strip()[:160]
        if not clean_key:
            return True
        try:
            async with self._sf() as session, session.begin():
                session.add(InboundEvent(source=source, event_key=clean_key))
                await session.flush()
            return True
        except IntegrityError:
            return False

    async def get_active_session(
        self, *, chat_id: str, user_open_id: str
    ) -> FeishuSessionRecord | None:
        now = utc_now()
        async with self._sf() as session, session.begin():
            rows = (
                (
                    await session.execute(
                        select(FeishuSession)
                        .where(
                            FeishuSession.chat_id == chat_id,
                            FeishuSession.user_open_id == user_open_id,
                            FeishuSession.state == SessionState.CLARIFYING.value,
                        )
                        .order_by(FeishuSession.id.desc())
                    )
                )
                .scalars()
                .all()
            )
            active: FeishuSession | None = None
            for row in rows:
                if row.expires_at <= now or active is not None:
                    row.state = SessionState.EXPIRED.value
                else:
                    active = row
            return self._to_record(active) if active is not None else None

    async def expire_session(self, session_id: int) -> None:
        async with self._sf() as session, session.begin():
            row = await session.get(FeishuSession, session_id)
            if row is not None and row.state == SessionState.CLARIFYING.value:
                row.state = SessionState.EXPIRED.value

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
        exp = utc_now() + timedelta(minutes=ttl_minutes)
        async with self._sf() as session, session.begin():
            row = FeishuSession(
                chat_id=chat_id,
                chat_type=chat_type,
                user_open_id=user_open_id,
                state=SessionState.CLARIFYING.value,
                turns_json=turns_json,
                presearch_json=presearch_json,
                round_count=0,
                run_id=None,
                expires_at=exp,
            )
            session.add(row)
            await session.flush()
            return self._to_record(row)

    async def update_session(
        self,
        session_id: int,
        *,
        turns_json: list[dict[str, Any]],
        presearch_json: list[dict[str, Any]],
        round_count: int,
        ttl_minutes: int,
    ) -> FeishuSessionRecord:
        exp = utc_now() + timedelta(minutes=ttl_minutes)
        async with self._sf() as session, session.begin():
            row = await session.get(FeishuSession, session_id)
            assert row is not None
            row.turns_json = turns_json
            row.presearch_json = presearch_json
            row.round_count = round_count
            row.expires_at = exp
            await session.flush()
            return self._to_record(row)

    async def mark_session_dispatched(self, session_id: int, *, run_id: int) -> None:
        async with self._sf() as session, session.begin():
            row = await session.get(FeishuSession, session_id)
            if row is not None:
                row.state = SessionState.DISPATCHED.value
                row.run_id = run_id

    async def set_report_feishu_message_id(self, report_id: int, message_id: str) -> None:
        async with self._sf() as session, session.begin():
            rep = await session.get(Report, report_id)
            if rep is not None:
                rep.feishu_message_id = message_id

    async def get_report_feishu_message_id(self, report_id: int) -> str | None:
        async with self._sf() as session:
            rep = await session.get(Report, report_id)
            return rep.feishu_message_id if rep is not None else None

    async def get_run_feishu_context(self, run_id: int) -> dict[str, Any] | None:
        async with self._sf() as session:
            run = await session.get(ResearchRun, run_id)
            return dict(run.feishu_context) if run and run.feishu_context else None
