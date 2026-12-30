"""Minimal portal store & services for runs, reports, settings snapshot, and public queries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import month_window, utc_now
from app.core.config import EnvSettings
from app.core.errors import ConflictError, NotFoundError
from app.db.enums import ReportStatus, RunStatus, RunType, WikiSyncStatus
from app.db.models import AppSetting, AuditLog, Evidence, Finding, Report, ResearchRun, ResearchStep
from app.retrieval.guards import canonicalize_url
from app.schemas.api import (
    EvidenceAdminDTO,
    FindingAdminDTO,
    PublicReportDetail,
    PublicReportSummary,
    PublicSourceItem,
    ReportAdminDetailDTO,
    RunDetailDTO,
    RunSummaryDTO,
    StepDTO,
)
from app.schemas.config import EffectiveConfig


@dataclass(frozen=True, slots=True)
class Actor:
    actor_type: str
    actor_id: str


class PortalStore(Protocol):
    async def load_effective_config(self, env: EnvSettings) -> EffectiveConfig: ...
    async def create_monthly_run(
        self, month: str, config_snapshot: dict[str, Any]
    ) -> tuple[RunDetailDTO, bool]: ...
    async def list_runs(self, *, status: str | None = None) -> list[RunSummaryDTO]: ...
    async def get_run_detail(self, run_id: int) -> RunDetailDTO: ...
    async def get_admin_report(self, report_id: int) -> ReportAdminDetailDTO: ...
    async def save_draft(
        self, report_id: int, *, markdown: str, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO: ...
    async def publish_report(
        self, report_id: int, *, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO: ...
    async def reject_report(
        self, report_id: int, *, note: str, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO: ...
    async def list_published_reports(
        self, *, run_type: str | None = None
    ) -> list[PublicReportSummary]: ...
    async def get_published_report_by_slug(self, slug: str) -> PublicReportDetail: ...


class PostgresPortalStore:
    """Async PostgreSQL implementation enforcing public/admin isolation & atomic transitions."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def load_effective_config(self, env: EnvSettings) -> EffectiveConfig:
        async with self._sf() as session:
            rows = (await session.execute(select(AppSetting))).scalars().all()
            overrides = {r.key: r.value_json for r in rows}
        return EffectiveConfig.from_env_and_overrides(env, overrides)

    async def _build_run_detail(self, session: AsyncSession, run: ResearchRun) -> RunDetailDTO:
        steps = (
            (
                await session.execute(
                    select(ResearchStep)
                    .where(ResearchStep.run_id == run.id)
                    .order_by(ResearchStep.id)
                )
            )
            .scalars()
            .all()
        )
        rep = (
            await session.execute(select(Report).where(Report.run_id == run.id))
        ).scalar_one_or_none()
        return RunDetailDTO(
            id=run.id,
            run_type=run.run_type,
            slug=run.slug,
            topic=run.topic,
            question=run.question,
            window_start=run.window_start,
            window_end=run.window_end,
            status=run.status,
            total_input_tokens=run.total_input_tokens,
            total_output_tokens=run.total_output_tokens,
            estimated_cost_usd=str(run.estimated_cost_usd),
            report_id=rep.id if rep else None,
            config_snapshot=dict(run.config_snapshot or {}),
            steps=[
                StepDTO(
                    step_name=s.step_name,
                    status=s.status,
                    attempt=s.attempt,
                    error_category=s.error_category,
                    error_summary=s.error_summary,
                    tokens_json=s.tokens_json,
                )
                for s in steps
            ],
        )

    async def create_monthly_run(
        self, month: str, config_snapshot: dict[str, Any]
    ) -> tuple[RunDetailDTO, bool]:
        win_start, win_end = month_window(month)
        key = f"monthly-{month}"
        topic = f"{month} 健康AI五情月报（华润三九视角）"
        question = (
            f"请分析 {win_start} 至 {win_end} 期间健康AI行业在政情、行情、竞情、客情、"
            "以及华润三九公开披露（我情）五个维度的关键变化。"
        )
        try:
            async with self._sf() as session, session.begin():
                existing = (
                    await session.execute(
                        select(ResearchRun).where(ResearchRun.idempotency_key == key)
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    return await self._build_run_detail(session, existing), False

                run = ResearchRun(
                    run_type=RunType.MONTHLY.value,
                    slug=key,
                    topic=topic,
                    question=question,
                    window_start=win_start,
                    window_end=win_end,
                    status=RunStatus.PENDING.value,
                    idempotency_key=key,
                    config_snapshot=config_snapshot,
                )
                session.add(run)
                await session.flush()
                return await self._build_run_detail(session, run), True
        except IntegrityError:
            async with self._sf() as session:
                existing = (
                    await session.execute(
                        select(ResearchRun).where(ResearchRun.idempotency_key == key)
                    )
                ).scalar_one()
                return await self._build_run_detail(session, existing), False

    async def list_runs(self, *, status: str | None = None) -> list[RunSummaryDTO]:
        async with self._sf() as session:
            stmt = select(ResearchRun).order_by(ResearchRun.id.desc())
            if status:
                stmt = stmt.where(ResearchRun.status == status)
            runs = (await session.execute(stmt)).scalars().all()
            rep_rows = (await session.execute(select(Report.id, Report.run_id))).all()
            rep_by_run = {r.run_id: r.id for r in rep_rows}
            return [
                RunSummaryDTO(
                    id=r.id,
                    run_type=r.run_type,
                    slug=r.slug,
                    topic=r.topic,
                    window_start=r.window_start,
                    window_end=r.window_end,
                    status=r.status,
                    total_input_tokens=r.total_input_tokens,
                    total_output_tokens=r.total_output_tokens,
                    estimated_cost_usd=str(r.estimated_cost_usd),
                    report_id=rep_by_run.get(r.id),
                )
                for r in runs
            ]

    async def get_run_detail(self, run_id: int) -> RunDetailDTO:
        async with self._sf() as session:
            run = await session.get(ResearchRun, run_id)
            if run is None:
                raise NotFoundError(f"Run {run_id} not found.")
            return await self._build_run_detail(session, run)

    async def _build_admin_report(
        self, session: AsyncSession, report: Report
    ) -> ReportAdminDetailDTO:
        run = await session.get(ResearchRun, report.run_id)
        assert run is not None
        evidences = (
            (
                await session.execute(
                    select(Evidence).where(Evidence.run_id == report.run_id).order_by(Evidence.id)
                )
            )
            .scalars()
            .all()
        )
        findings = (
            (
                await session.execute(
                    select(Finding).where(Finding.run_id == report.run_id).order_by(Finding.id)
                )
            )
            .scalars()
            .all()
        )
        return ReportAdminDetailDTO(
            id=report.id,
            run_id=report.run_id,
            slug=run.slug,
            status=report.status,
            title=report.title,
            summary=report.summary,
            draft_markdown=report.draft_markdown,
            draft_version=report.draft_version,
            published_markdown=report.published_markdown,
            published_version=report.published_version,
            published_at=report.published_at,
            review_note=report.review_note,
            wiki_sync_status=report.wiki_sync_status,
            wiki_sync_error=report.wiki_sync_error,
            findings=[
                FindingAdminDTO(
                    id=f.id,
                    perspective=f.perspective,
                    statement=f.statement,
                    analysis=f.analysis,
                    impact_level=f.impact_level,
                    confidence=f.confidence,
                    evidence_ids=list(f.evidence_ids or []),
                    gate_passed=f.gate_passed,
                    gate_reason=f.gate_reason,
                )
                for f in findings
            ],
            evidences=[
                EvidenceAdminDTO(
                    id=e.id,
                    perspective=e.perspective,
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
                for e in evidences
            ],
        )

    async def get_admin_report(self, report_id: int) -> ReportAdminDetailDTO:
        async with self._sf() as session:
            report = await session.get(Report, report_id)
            if report is None:
                raise NotFoundError(f"Report {report_id} not found.")
            return await self._build_admin_report(session, report)

    async def save_draft(
        self, report_id: int, *, markdown: str, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO:
        async with self._sf() as session, session.begin():
            report = (
                await session.execute(
                    select(Report).where(Report.id == report_id).with_for_update()
                )
            ).scalar_one_or_none()
            if report is None:
                raise NotFoundError(f"Report {report_id} not found.")
            if report.draft_version != expected_version:
                raise ConflictError(
                    f"Draft version conflict: expected {expected_version}, "
                    f"current is {report.draft_version}."
                )
            report.draft_markdown = markdown
            report.draft_version += 1
            session.add(
                AuditLog(
                    actor_type=actor.actor_type,
                    actor_id=actor.actor_id,
                    action="save_draft",
                    target_type="report",
                    target_id=str(report.id),
                    payload={"draft_version": report.draft_version},
                )
            )
            await session.flush()
            return await self._build_admin_report(session, report)

    async def publish_report(
        self, report_id: int, *, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO:
        allowed = {
            ReportStatus.READY_FOR_REVIEW.value,
            ReportStatus.REJECTED.value,
            ReportStatus.PUBLISHED.value,
        }
        now = utc_now()
        async with self._sf() as session, session.begin():
            report = (
                await session.execute(
                    select(Report).where(Report.id == report_id).with_for_update()
                )
            ).scalar_one_or_none()
            if report is None:
                raise NotFoundError(f"Report {report_id} not found.")
            if report.draft_version != expected_version:
                raise ConflictError(
                    f"Draft version conflict: expected {expected_version}, "
                    f"current is {report.draft_version}."
                )
            if report.status not in allowed:
                raise ConflictError(f"Cannot publish report from status {report.status}.")

            report.status = ReportStatus.PUBLISHED.value
            report.published_markdown = report.draft_markdown
            report.published_version += 1
            report.published_at = now
            report.wiki_sync_status = WikiSyncStatus.PENDING.value
            report.wiki_sync_error = None

            run = await session.get(ResearchRun, report.run_id)
            if run is not None:
                run.status = RunStatus.PUBLISHED.value

            session.add(
                AuditLog(
                    actor_type=actor.actor_type,
                    actor_id=actor.actor_id,
                    action="publish",
                    target_type="report",
                    target_id=str(report.id),
                    payload={
                        "draft_version": report.draft_version,
                        "published_version": report.published_version,
                    },
                )
            )
            await session.flush()
            return await self._build_admin_report(session, report)

    async def reject_report(
        self, report_id: int, *, note: str, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO:
        async with self._sf() as session, session.begin():
            report = (
                await session.execute(
                    select(Report).where(Report.id == report_id).with_for_update()
                )
            ).scalar_one_or_none()
            if report is None:
                raise NotFoundError(f"Report {report_id} not found.")
            if report.draft_version != expected_version:
                raise ConflictError(
                    f"Draft version conflict: expected {expected_version}, "
                    f"current is {report.draft_version}."
                )
            report.status = ReportStatus.REJECTED.value
            report.review_note = note
            run = await session.get(ResearchRun, report.run_id)
            if run is not None:
                run.status = RunStatus.REJECTED.value

            session.add(
                AuditLog(
                    actor_type=actor.actor_type,
                    actor_id=actor.actor_id,
                    action="reject",
                    target_type="report",
                    target_id=str(report.id),
                    payload={"note": note, "draft_version": report.draft_version},
                )
            )
            await session.flush()
            return await self._build_admin_report(session, report)

    # --- Public Queries: strictly hardcoded status == PUBLISHED, zero draft/artifact leakage ---

    async def list_published_reports(
        self, *, run_type: str | None = None
    ) -> list[PublicReportSummary]:
        async with self._sf() as session:
            stmt = (
                select(Report, ResearchRun)
                .join(ResearchRun, Report.run_id == ResearchRun.id)
                .where(Report.status == ReportStatus.PUBLISHED.value)
                .order_by(Report.published_at.desc())
            )
            if run_type:
                stmt = stmt.where(ResearchRun.run_type == run_type)
            rows = (await session.execute(stmt)).all()
            return [
                PublicReportSummary(
                    slug=run.slug,
                    title=rep.title,
                    run_type=run.run_type,
                    window_start=run.window_start,
                    window_end=run.window_end,
                    published_at=rep.published_at,
                    summary=rep.summary,
                )
                for rep, run in rows
            ]

    async def get_published_report_by_slug(self, slug: str) -> PublicReportDetail:
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(Report, ResearchRun)
                    .join(ResearchRun, Report.run_id == ResearchRun.id)
                    .where(
                        ResearchRun.slug == slug,
                        Report.status == ReportStatus.PUBLISHED.value,
                    )
                )
            ).one_or_none()
            if row is None:
                raise NotFoundError(f"Published report {slug!r} not found.")
            rep, run = row

            passed_findings = (
                (
                    await session.execute(
                        select(Finding).where(
                            Finding.run_id == run.id, Finding.gate_passed.is_(True)
                        )
                    )
                )
                .scalars()
                .all()
            )
            ev_ids = sorted({eid for f in passed_findings for eid in (f.evidence_ids or [])})
            sources: list[PublicSourceItem] = []
            seen_urls: set[str] = set()
            if ev_ids:
                evidences = (
                    (
                        await session.execute(
                            select(Evidence).where(Evidence.id.in_(ev_ids)).order_by(Evidence.id)
                        )
                    )
                    .scalars()
                    .all()
                )
                for e in evidences:
                    canon_url = canonicalize_url(e.url)
                    if canon_url in seen_urls:
                        continue
                    seen_urls.add(canon_url)
                    sources.append(
                        PublicSourceItem(
                            url=canon_url,
                            title=e.title,
                            publisher=e.publisher,
                            published_at=e.published_at,
                            date_unknown=e.date_unknown,
                        )
                    )

            return PublicReportDetail(
                slug=run.slug,
                title=rep.title,
                run_type=run.run_type,
                window_start=run.window_start,
                window_end=run.window_end,
                published_at=rep.published_at,
                published_version=rep.published_version,
                summary=rep.summary,
                markdown=rep.published_markdown or "",
                sources=sources,
            )
