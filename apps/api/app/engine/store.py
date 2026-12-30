"""Persistence repository protocol and async PostgreSQL implementation for the engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import utc_now
from app.core.errors import NotFoundError
from app.db.enums import ReportStatus, RunStatus, StepName, StepStatus, WikiSyncStatus
from app.db.models import Evidence, Finding, Report, ResearchRun, ResearchStep
from app.engine.dag import ALL_STEPS


@dataclass(slots=True)
class RunRecord:
    id: int
    run_type: str
    slug: str
    topic: str
    question: str
    window_start: date
    window_end: date
    status: str
    config_snapshot: dict[str, Any]


@dataclass(slots=True)
class StepRecord:
    step_name: str
    status: str
    attempt: int
    input_hash: str | None
    output_hash: str | None
    output_json: dict[str, Any] | None
    error_category: str | None
    error_summary: str | None
    tokens_json: dict[str, Any] | None


@dataclass(slots=True)
class EvidenceDraft:
    perspective: str
    step_name: str
    source_type: str
    url: str
    publisher: str | None
    title: str
    published_at: date | None
    date_unknown: bool
    source_location: str | None
    quoted_text: str
    snapshot_sha: str | None = None
    figure_sha: str | None = None


@dataclass(slots=True)
class FindingDraft:
    perspective: str
    step_name: str
    statement: str
    analysis: str
    impact_level: str
    confidence: float
    local_evidence_indices: list[int] = field(default_factory=list)


@dataclass(slots=True)
class StoredEvidence:
    id: int
    perspective: str
    step_name: str
    source_type: str
    url: str
    publisher: str | None
    title: str
    published_at: date | None
    date_unknown: bool
    source_location: str | None
    quoted_text: str
    snapshot_sha: str | None
    figure_sha: str | None


@dataclass(slots=True)
class StoredFinding:
    id: int
    perspective: str
    step_name: str
    statement: str
    analysis: str
    impact_level: str
    confidence: float
    evidence_ids: list[int]
    gate_passed: bool
    gate_reason: str | None


class RunRepository(Protocol):
    async def get_run(self, run_id: int) -> RunRecord: ...
    async def ensure_steps(self, run_id: int) -> dict[str, StepRecord]: ...
    async def get_steps(self, run_id: int) -> dict[str, StepRecord]: ...
    async def mark_run_running(self, run_id: int) -> None: ...
    async def mark_run_failed(self, run_id: int) -> None: ...
    async def reset_steps(self, run_id: int, step_names: list[StepName]) -> None: ...
    async def mark_step_running(self, run_id: int, step_name: StepName, input_hash: str) -> int: ...
    async def save_step_success(
        self,
        run_id: int,
        step_name: StepName,
        *,
        output_json: dict[str, Any],
        output_hash: str,
        latency_ms: int,
        tokens_json: dict[str, Any],
        evidences: list[EvidenceDraft] | None = None,
        findings: list[FindingDraft] | None = None,
    ) -> None: ...
    async def save_step_failure(
        self,
        run_id: int,
        step_name: StepName,
        *,
        error_category: str,
        error_summary: str,
        latency_ms: int,
        tokens_json: dict[str, Any] | None = None,
    ) -> None: ...
    async def get_evidences_and_findings(
        self, run_id: int
    ) -> tuple[list[StoredEvidence], list[StoredFinding]]: ...
    async def update_gate_results(
        self, run_id: int, updates: list[tuple[int, bool, str]]
    ) -> None: ...
    async def mark_run_ready(
        self,
        run_id: int,
        *,
        title: str,
        summary: str,
        draft_markdown: str,
    ) -> int: ...


def _to_step_record(row: ResearchStep) -> StepRecord:
    return StepRecord(
        step_name=row.step_name,
        status=row.status,
        attempt=row.attempt,
        input_hash=row.input_hash,
        output_hash=row.output_hash,
        output_json=row.output_json,
        error_category=row.error_category,
        error_summary=row.error_summary,
        tokens_json=row.tokens_json,
    )


class PostgresRunRepository:
    """Transactional PostgreSQL persistence for durable checkpointed execution."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def get_run(self, run_id: int) -> RunRecord:
        async with self._sf() as session:
            run = await session.get(ResearchRun, run_id)
            if run is None:
                raise NotFoundError(f"Run {run_id} not found.")
            return RunRecord(
                id=run.id,
                run_type=run.run_type,
                slug=run.slug,
                topic=run.topic,
                question=run.question,
                window_start=run.window_start,
                window_end=run.window_end,
                status=run.status,
                config_snapshot=dict(run.config_snapshot or {}),
            )

    async def ensure_steps(self, run_id: int) -> dict[str, StepRecord]:
        async with self._sf() as session, session.begin():
            rows = (
                (await session.execute(select(ResearchStep).where(ResearchStep.run_id == run_id)))
                .scalars()
                .all()
            )
            existing = {r.step_name: r for r in rows}
            for step in ALL_STEPS:
                if step.value not in existing:
                    row = ResearchStep(
                        run_id=run_id,
                        step_name=step.value,
                        status=StepStatus.PENDING.value,
                        attempt=0,
                    )
                    session.add(row)
                    existing[step.value] = row
            await session.flush()
            return {k: _to_step_record(v) for k, v in existing.items()}

    async def get_steps(self, run_id: int) -> dict[str, StepRecord]:
        async with self._sf() as session:
            rows = (
                (await session.execute(select(ResearchStep).where(ResearchStep.run_id == run_id)))
                .scalars()
                .all()
            )
            return {r.step_name: _to_step_record(r) for r in rows}

    async def mark_run_running(self, run_id: int) -> None:
        now = utc_now()
        async with self._sf() as session, session.begin():
            run = await session.get(ResearchRun, run_id)
            if run is None:
                raise NotFoundError(f"Run {run_id} not found.")
            run.status = RunStatus.RUNNING.value
            if run.started_at is None:
                run.started_at = now
            run.finished_at = None
            run.heartbeat_at = now

    async def mark_run_failed(self, run_id: int) -> None:
        now = utc_now()
        async with self._sf() as session, session.begin():
            run = await session.get(ResearchRun, run_id)
            if run is None:
                raise NotFoundError(f"Run {run_id} not found.")
            run.status = RunStatus.FAILED.value
            run.finished_at = now
            run.heartbeat_at = now

    async def reset_steps(self, run_id: int, step_names: list[StepName]) -> None:
        if not step_names:
            return
        names = [s.value for s in step_names]
        async with self._sf() as session, session.begin():
            rows = (
                (
                    await session.execute(
                        select(ResearchStep).where(
                            ResearchStep.run_id == run_id, ResearchStep.step_name.in_(names)
                        )
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                row.status = StepStatus.PENDING.value
                row.output_hash = None
                row.output_json = None
                row.error_category = None
                row.error_summary = None

    async def mark_step_running(self, run_id: int, step_name: StepName, input_hash: str) -> int:
        now = utc_now()
        async with self._sf() as session, session.begin():
            row = (
                await session.execute(
                    select(ResearchStep).where(
                        ResearchStep.run_id == run_id,
                        ResearchStep.step_name == step_name.value,
                    )
                )
            ).scalar_one()
            row.status = StepStatus.RUNNING.value
            row.attempt += 1
            row.input_hash = input_hash
            row.error_category = None
            row.error_summary = None
            row.started_at = now
            row.finished_at = None

            run = await session.get(ResearchRun, run_id)
            if run is not None:
                run.heartbeat_at = now
            return row.attempt

    async def _recompute_run_totals(
        self, session: AsyncSession, run_id: int, now: datetime
    ) -> None:
        rows = (
            (await session.execute(select(ResearchStep).where(ResearchStep.run_id == run_id)))
            .scalars()
            .all()
        )
        total_in = 0
        total_out = 0
        total_cost = Decimal("0")
        for step in rows:
            tok = step.tokens_json or {}
            total_in += int(tok.get("input_tokens") or 0)
            total_out += int(tok.get("output_tokens") or 0)
            total_cost += Decimal(str(tok.get("estimated_cost_usd") or "0"))

        run = await session.get(ResearchRun, run_id)
        if run is not None:
            run.total_input_tokens = total_in
            run.total_output_tokens = total_out
            run.estimated_cost_usd = total_cost.quantize(Decimal("0.000001"))
            run.heartbeat_at = now

    async def save_step_success(
        self,
        run_id: int,
        step_name: StepName,
        *,
        output_json: dict[str, Any],
        output_hash: str,
        latency_ms: int,
        tokens_json: dict[str, Any],
        evidences: list[EvidenceDraft] | None = None,
        findings: list[FindingDraft] | None = None,
    ) -> None:
        now = utc_now()
        async with self._sf() as session, session.begin():
            if evidences is not None or findings is not None:
                await session.execute(
                    delete(Finding).where(
                        Finding.run_id == run_id, Finding.step_name == step_name.value
                    )
                )
                await session.execute(
                    delete(Evidence).where(
                        Evidence.run_id == run_id, Evidence.step_name == step_name.value
                    )
                )

                ev_ids: list[int] = []
                for ev in evidences or []:
                    ev_row = Evidence(
                        run_id=run_id,
                        perspective=ev.perspective,
                        step_name=ev.step_name,
                        source_type=ev.source_type,
                        url=ev.url,
                        publisher=ev.publisher,
                        title=ev.title,
                        published_at=ev.published_at,
                        date_unknown=ev.date_unknown,
                        source_location=ev.source_location,
                        quoted_text=ev.quoted_text,
                        snapshot_sha=ev.snapshot_sha,
                        figure_sha=ev.figure_sha,
                    )
                    session.add(ev_row)
                    await session.flush()
                    ev_ids.append(ev_row.id)

                for fd in findings or []:
                    mapped_ids = [ev_ids[i] for i in fd.local_evidence_indices]
                    session.add(
                        Finding(
                            run_id=run_id,
                            perspective=fd.perspective,
                            step_name=fd.step_name,
                            statement=fd.statement,
                            analysis=fd.analysis,
                            impact_level=fd.impact_level,
                            confidence=fd.confidence,
                            evidence_ids=mapped_ids,
                            gate_passed=False,
                            gate_reason=None,
                        )
                    )

            row = (
                await session.execute(
                    select(ResearchStep).where(
                        ResearchStep.run_id == run_id,
                        ResearchStep.step_name == step_name.value,
                    )
                )
            ).scalar_one()
            row.status = StepStatus.SUCCESS.value
            row.output_json = output_json
            row.output_hash = output_hash
            row.latency_ms = latency_ms
            row.tokens_json = tokens_json
            row.error_category = None
            row.error_summary = None
            row.finished_at = now
            await self._recompute_run_totals(session, run_id, now)

    async def save_step_failure(
        self,
        run_id: int,
        step_name: StepName,
        *,
        error_category: str,
        error_summary: str,
        latency_ms: int,
        tokens_json: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now()
        async with self._sf() as session, session.begin():
            row = (
                await session.execute(
                    select(ResearchStep).where(
                        ResearchStep.run_id == run_id,
                        ResearchStep.step_name == step_name.value,
                    )
                )
            ).scalar_one()
            row.status = StepStatus.FAILED.value
            row.error_category = error_category
            row.error_summary = error_summary[:2000]
            row.latency_ms = latency_ms
            if tokens_json is not None:
                row.tokens_json = tokens_json
            row.finished_at = now
            await self._recompute_run_totals(session, run_id, now)

    async def get_evidences_and_findings(
        self, run_id: int
    ) -> tuple[list[StoredEvidence], list[StoredFinding]]:
        async with self._sf() as session:
            ev_rows = (
                (
                    await session.execute(
                        select(Evidence).where(Evidence.run_id == run_id).order_by(Evidence.id)
                    )
                )
                .scalars()
                .all()
            )
            fd_rows = (
                (
                    await session.execute(
                        select(Finding).where(Finding.run_id == run_id).order_by(Finding.id)
                    )
                )
                .scalars()
                .all()
            )
            evidences = [
                StoredEvidence(
                    id=e.id,
                    perspective=e.perspective,
                    step_name=e.step_name,
                    source_type=e.source_type,
                    url=e.url,
                    publisher=e.publisher,
                    title=e.title,
                    published_at=e.published_at,
                    date_unknown=e.date_unknown,
                    source_location=e.source_location,
                    quoted_text=e.quoted_text,
                    snapshot_sha=e.snapshot_sha,
                    figure_sha=e.figure_sha,
                )
                for e in ev_rows
            ]
            findings = [
                StoredFinding(
                    id=f.id,
                    perspective=f.perspective,
                    step_name=f.step_name,
                    statement=f.statement,
                    analysis=f.analysis,
                    impact_level=f.impact_level,
                    confidence=f.confidence,
                    evidence_ids=list(f.evidence_ids or []),
                    gate_passed=f.gate_passed,
                    gate_reason=f.gate_reason,
                )
                for f in fd_rows
            ]
            return evidences, findings

    async def update_gate_results(self, run_id: int, updates: list[tuple[int, bool, str]]) -> None:
        if not updates:
            return
        by_id = {fid: (passed, reason) for fid, passed, reason in updates}
        async with self._sf() as session, session.begin():
            rows = (
                (
                    await session.execute(
                        select(Finding).where(
                            Finding.run_id == run_id, Finding.id.in_(list(by_id.keys()))
                        )
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                passed, reason = by_id[row.id]
                row.gate_passed = passed
                row.gate_reason = reason[:1000]

    async def mark_run_ready(
        self,
        run_id: int,
        *,
        title: str,
        summary: str,
        draft_markdown: str,
    ) -> int:
        now = utc_now()
        async with self._sf() as session, session.begin():
            run = await session.get(ResearchRun, run_id)
            if run is None:
                raise NotFoundError(f"Run {run_id} not found.")
            run.status = RunStatus.READY_FOR_REVIEW.value
            run.finished_at = now
            run.heartbeat_at = now

            report = (
                await session.execute(select(Report).where(Report.run_id == run_id))
            ).scalar_one_or_none()
            if report is None:
                report = Report(
                    run_id=run_id,
                    status=ReportStatus.READY_FOR_REVIEW.value,
                    title=title[:256],
                    summary=summary,
                    draft_markdown=draft_markdown,
                    draft_version=1,
                    published_version=0,
                    wiki_sync_status=WikiSyncStatus.NOT_APPLICABLE.value,
                )
                session.add(report)
                await session.flush()
            else:
                report.status = ReportStatus.READY_FOR_REVIEW.value
                report.title = title[:256]
                report.summary = summary
                report.draft_markdown = draft_markdown
                report.draft_version += 1
            return report.id
