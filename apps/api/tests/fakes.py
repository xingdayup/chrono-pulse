"""In-memory test doubles for offline unit testing of engine and closed-loop services."""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.clock import month_window, utc_now
from app.core.config import EnvSettings
from app.core.errors import ConflictError, NotFoundError, StepExecutionError
from app.db.enums import (
    PERSPECTIVE_STEPS,
    ErrorCategory,
    ReportStatus,
    RunStatus,
    RunType,
    StepName,
    StepStatus,
    WikiSyncStatus,
)
from app.engine.dag import ALL_STEPS
from app.engine.store import (
    EvidenceDraft,
    FindingDraft,
    RunRecord,
    StepRecord,
    StoredEvidence,
    StoredFinding,
)
from app.llm.usage import Usage, estimate_cost_usd
from app.retrieval.safe_fetcher import FetchedDoc
from app.retrieval.search_tavily import SearchHit, SearchQuery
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
from app.schemas.config import SECTION_MODELS, EffectiveConfig
from app.schemas.llm_io import (
    CitationRef,
    DraftFinding,
    FigureInsightOutput,
    GapReflectionOutput,
    GateVerdict,
    PerspectiveDraftOutput,
    PerspectivePlan,
    PlanOutput,
    SemanticGateOutput,
    SynthesisOutput,
)
from app.services.portal_store import Actor

T = TypeVar("T", bound=BaseModel)


@dataclass(slots=True)
class InMemoryReport:
    id: int
    run_id: int
    status: str
    title: str
    summary: str | None
    draft_markdown: str
    draft_version: int = 1
    published_markdown: str | None = None
    published_version: int = 0
    published_at: datetime | None = None
    review_note: str | None = None
    wiki_sync_status: str = WikiSyncStatus.NOT_APPLICABLE.value


class InMemoryRunRepository:
    """In-memory RunRepository + minimal report/audit storage for offline unit tests."""

    def __init__(self) -> None:
        self.runs: dict[int, RunRecord] = {}
        self.run_totals: dict[int, dict[str, Any]] = {}
        self.idempotency_index: dict[str, int] = {}
        self.slug_index: dict[str, int] = {}
        self.steps: dict[int, dict[str, StepRecord]] = {}
        self.evidences: dict[int, list[StoredEvidence]] = {}
        self.findings: dict[int, list[StoredFinding]] = {}
        self.reports: dict[int, InMemoryReport] = {}
        self.report_by_run: dict[int, int] = {}
        self.audit_logs: list[dict[str, Any]] = []
        self._next_run_id = 1
        self._next_ev_id = 1
        self._next_fd_id = 1
        self._next_report_id = 1

    def create_run(
        self,
        *,
        run_type: str,
        slug: str,
        topic: str,
        question: str,
        window_start: date,
        window_end: date,
        idempotency_key: str,
        config_snapshot: dict[str, Any],
    ) -> tuple[RunRecord, bool]:
        if idempotency_key in self.idempotency_index:
            return self.runs[self.idempotency_index[idempotency_key]], False
        rid = self._next_run_id
        self._next_run_id += 1
        rec = RunRecord(
            id=rid,
            run_type=run_type,
            slug=slug,
            topic=topic,
            question=question,
            window_start=window_start,
            window_end=window_end,
            status=RunStatus.PENDING.value,
            config_snapshot=config_snapshot,
        )
        self.runs[rid] = rec
        self.run_totals[rid] = {
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "estimated_cost_usd": Decimal("0"),
        }
        self.idempotency_index[idempotency_key] = rid
        self.slug_index[slug] = rid
        self.evidences[rid] = []
        self.findings[rid] = []
        return rec, True

    async def get_run(self, run_id: int) -> RunRecord:
        if run_id not in self.runs:
            raise NotFoundError(f"Run {run_id} not found.")
        return self.runs[run_id]

    async def ensure_steps(self, run_id: int) -> dict[str, StepRecord]:
        step_map = self.steps.setdefault(run_id, {})
        for s in ALL_STEPS:
            if s.value not in step_map:
                step_map[s.value] = StepRecord(
                    step_name=s.value,
                    status=StepStatus.PENDING.value,
                    attempt=0,
                    input_hash=None,
                    output_hash=None,
                    output_json=None,
                    error_category=None,
                    error_summary=None,
                    tokens_json=None,
                )
        return dict(step_map)

    async def get_steps(self, run_id: int) -> dict[str, StepRecord]:
        return dict(self.steps.get(run_id, {}))

    async def mark_run_running(self, run_id: int) -> None:
        self.runs[run_id].status = RunStatus.RUNNING.value

    async def mark_run_failed(self, run_id: int) -> None:
        self.runs[run_id].status = RunStatus.FAILED.value

    async def reset_steps(self, run_id: int, step_names: list[StepName]) -> None:
        step_map = self.steps.get(run_id, {})
        for s in step_names:
            if s.value in step_map:
                st = step_map[s.value]
                st.status = StepStatus.PENDING.value
                st.output_hash = None
                st.output_json = None
                st.error_category = None
                st.error_summary = None

    async def mark_step_running(self, run_id: int, step_name: StepName, input_hash: str) -> int:
        st = self.steps[run_id][step_name.value]
        st.status = StepStatus.RUNNING.value
        st.attempt += 1
        st.input_hash = input_hash
        st.error_category = None
        st.error_summary = None
        return st.attempt

    def _recompute_totals(self, run_id: int) -> None:
        total_in = 0
        total_out = 0
        total_cost = Decimal("0")
        for st in self.steps.get(run_id, {}).values():
            tok = st.tokens_json or {}
            total_in += int(tok.get("input_tokens") or 0)
            total_out += int(tok.get("output_tokens") or 0)
            total_cost += Decimal(str(tok.get("estimated_cost_usd") or "0"))
        self.run_totals[run_id] = {
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "estimated_cost_usd": total_cost.quantize(Decimal("0.000001")),
        }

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
        if evidences is not None or findings is not None:
            self.findings[run_id] = [
                f for f in self.findings[run_id] if f.step_name != step_name.value
            ]
            self.evidences[run_id] = [
                e for e in self.evidences[run_id] if e.step_name != step_name.value
            ]
            ev_ids: list[int] = []
            for ev in evidences or []:
                eid = self._next_ev_id
                self._next_ev_id += 1
                self.evidences[run_id].append(
                    StoredEvidence(
                        id=eid,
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
                )
                ev_ids.append(eid)
            for fd in findings or []:
                fid = self._next_fd_id
                self._next_fd_id += 1
                self.findings[run_id].append(
                    StoredFinding(
                        id=fid,
                        perspective=fd.perspective,
                        step_name=fd.step_name,
                        statement=fd.statement,
                        analysis=fd.analysis,
                        impact_level=fd.impact_level,
                        confidence=fd.confidence,
                        evidence_ids=[ev_ids[i] for i in fd.local_evidence_indices],
                        gate_passed=False,
                        gate_reason=None,
                    )
                )

        st = self.steps[run_id][step_name.value]
        st.status = StepStatus.SUCCESS.value
        st.output_json = output_json
        st.output_hash = output_hash
        st.tokens_json = tokens_json
        st.error_category = None
        st.error_summary = None
        self._recompute_totals(run_id)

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
        st = self.steps[run_id][step_name.value]
        st.status = StepStatus.FAILED.value
        st.error_category = error_category
        st.error_summary = error_summary
        if tokens_json is not None:
            st.tokens_json = tokens_json
        self._recompute_totals(run_id)

    async def get_evidences_and_findings(
        self, run_id: int
    ) -> tuple[list[StoredEvidence], list[StoredFinding]]:
        return list(self.evidences.get(run_id, [])), list(self.findings.get(run_id, []))

    async def update_gate_results(self, run_id: int, updates: list[tuple[int, bool, str]]) -> None:
        by_id = {fid: (passed, reason) for fid, passed, reason in updates}
        for f in self.findings.get(run_id, []):
            if f.id in by_id:
                f.gate_passed, f.gate_reason = by_id[f.id]

    async def mark_run_ready(
        self,
        run_id: int,
        *,
        title: str,
        summary: str,
        draft_markdown: str,
    ) -> int:
        self.runs[run_id].status = RunStatus.READY_FOR_REVIEW.value
        existing_id = self.report_by_run.get(run_id)
        if existing_id is None:
            rep_id = self._next_report_id
            self._next_report_id += 1
            self.reports[rep_id] = InMemoryReport(
                id=rep_id,
                run_id=run_id,
                status=ReportStatus.READY_FOR_REVIEW.value,
                title=title,
                summary=summary,
                draft_markdown=draft_markdown,
                draft_version=1,
            )
            self.report_by_run[run_id] = rep_id
            return rep_id
        rep = self.reports[existing_id]
        rep.status = ReportStatus.READY_FOR_REVIEW.value
        rep.title = title
        rep.summary = summary
        rep.draft_markdown = draft_markdown
        rep.draft_version += 1
        return rep.id

    def publish_report(
        self, report_id: int, expected_version: int, actor_id: str
    ) -> InMemoryReport:
        rep = self.reports.get(report_id)
        if rep is None:
            raise NotFoundError(f"Report {report_id} not found.")
        if rep.draft_version != expected_version:
            raise ConflictError("Draft version mismatch.")
        if rep.status not in {
            ReportStatus.READY_FOR_REVIEW.value,
            ReportStatus.REJECTED.value,
            ReportStatus.PUBLISHED.value,
        }:
            raise ConflictError(f"Cannot publish report in status {rep.status}.")
        rep.status = ReportStatus.PUBLISHED.value
        rep.published_markdown = rep.draft_markdown
        rep.published_version += 1
        rep.published_at = utc_now()
        self.runs[rep.run_id].status = RunStatus.PUBLISHED.value
        self.audit_logs.append(
            {
                "actor_id": actor_id,
                "action": "publish",
                "target_id": str(report_id),
                "published_version": rep.published_version,
            }
        )
        return rep


@dataclass
class FakeSearcher:
    """Deterministic in-memory searcher keyed by perspective keyword."""

    fail_keywords: set[str] = field(default_factory=set)
    url_overrides: dict[str, tuple[str, str]] = field(default_factory=dict)
    search_calls: list[str] = field(default_factory=list)

    async def search(self, q: SearchQuery, *, channel: str = "OPEN") -> list[SearchHit]:
        self.search_calls.append(f"{channel}:{q.query}")
        for kw in self.fail_keywords:
            if kw in q.query:
                raise StepExecutionError(
                    ErrorCategory.SEARCH_EMPTY.value,
                    f"Simulated empty search for {kw}",
                )
        if channel == "OPEN":
            return []

        url_map = {
            "POLITICS": (
                "https://www.nhsa.gov.cn/art/2026/11/10/policy.html",
                "国家医保局AI新规",
            ),
            "MARKET": (
                "https://vcbeat.top/news/20261112_market.html",
                "2026健康AI融资月报",
            ),
            "COMPETITOR": (
                "https://static.cninfo.com.cn/20261115_comp.html",
                "讯飞医疗大模型进展",
            ),
            "CUSTOMER": (
                "https://www.ccgp.gov.cn/20261118_bid.html",
                "三甲医院AI影像招标",
            ),
            "COMPANY": (
                "https://www.999.com.cn/news/20261120_cr999.html",
                "华润三九公开动态",
            ),
        }
        url_map.update(self.url_overrides)
        if "FOLLOWUP" in q.query:
            return [
                SearchHit(
                    url="https://www.nhc.gov.cn/art/2026/11/22/followup_policy.html",
                    title="国家卫健委补充细则",
                    snippet="补充检索命中的细则",
                    channel=channel,
                )
            ]
        for key, (url, title) in url_map.items():
            if key in q.query:
                return [SearchHit(url=url, title=title, snippet=title, channel=channel)]
        return []


@dataclass
class FakeDisclosureClient:
    """Offline mock for CninfoClient returning deterministic statutory disclosure hits."""

    hits_by_code: dict[str, list[SearchHit]] = field(default_factory=dict)
    calls: list[list[str]] = field(default_factory=list)

    async def fetch_disclosures(
        self,
        tickers,
        *,
        start_date: date,
        end_date: date,
        max_per_ticker: int = 3,
    ) -> list[SearchHit]:
        codes = [t.code for t in tickers]
        self.calls.append(codes)
        out: list[SearchHit] = []
        for code in codes:
            out.extend(self.hits_by_code.get(code, [])[:max_per_ticker])
        return out


class InMemoryPortalStore:
    """In-memory PortalStore backed by InMemoryRunRepository for fast HTTP closed-loop tests."""

    def __init__(self, repo: InMemoryRunRepository) -> None:
        self._repo = repo
        self.settings_overrides: dict[str, dict[str, Any]] = {}
        self.settings_versions: dict[str, int] = {k: 0 for k in SECTION_MODELS}

    async def load_effective_config(self, env: EnvSettings) -> EffectiveConfig:
        eff, _ = await self.get_settings_bundle(env)
        return eff

    async def get_settings_bundle(
        self, env: EnvSettings
    ) -> tuple[EffectiveConfig, dict[str, int]]:
        eff = EffectiveConfig.from_env_and_overrides(env, self.settings_overrides)
        return eff, dict(self.settings_versions)

    async def update_setting_section(
        self,
        section: str,
        *,
        value: dict[str, Any],
        expected_version: int,
        env: EnvSettings,
        actor: Actor,
    ) -> tuple[EffectiveConfig, dict[str, int]]:
        model_cls = SECTION_MODELS.get(section)
        if model_cls is None:
            raise NotFoundError(f"Unknown settings section: {section!r}")
        validated = model_cls.model_validate(value)
        current_ver = self.settings_versions.get(section, 0)
        if current_ver != expected_version:
            raise ConflictError(
                f"Settings version conflict for {section!r}: "
                f"expected {expected_version}, current is {current_ver}."
            )
        self.settings_overrides[section] = validated.model_dump(mode="json")
        self.settings_versions[section] = current_ver + 1
        self._repo.audit_logs.append(
            {
                "actor_id": actor.actor_id,
                "action": "update_settings",
                "target_id": section,
                "version": self.settings_versions[section],
            }
        )
        return await self.get_settings_bundle(env)

    async def is_registered_artifact(self, sha256: str) -> bool:
        normalized = sha256.strip().lower()
        for ev_list in self._repo.evidences.values():
            for ev in ev_list:
                if ev.snapshot_sha == normalized or ev.figure_sha == normalized:
                    return True
        return False

    async def recover_interrupted_state(self) -> tuple[int, list[int]]:
        recovered = 0
        for rid, run in self._repo.runs.items():
            if run.status == RunStatus.RUNNING.value:
                run.status = RunStatus.FAILED.value
                recovered += 1
                for step in self._repo.steps.get(rid, {}).values():
                    if step.status == StepStatus.RUNNING.value:
                        step.status = StepStatus.FAILED.value
                        step.error_category = ErrorCategory.INTERRUPTED.value
                        step.error_summary = "Interrupted on restart."
        pending_wiki = [
            rep.id
            for rep in self._repo.reports.values()
            if rep.status == ReportStatus.PUBLISHED.value
            and rep.wiki_sync_status == WikiSyncStatus.PENDING.value
        ]
        return recovered, pending_wiki

    def _run_detail(self, run_id: int) -> RunDetailDTO:
        run = self._repo.runs[run_id]
        totals = self._repo.run_totals[run_id]
        steps = [
            StepDTO(
                step_name=s.step_name,
                status=s.status,
                attempt=s.attempt,
                error_category=s.error_category,
                error_summary=s.error_summary,
                tokens_json=s.tokens_json,
            )
            for s in self._repo.steps.get(run_id, {}).values()
        ]
        return RunDetailDTO(
            id=run.id,
            run_type=run.run_type,
            slug=run.slug,
            topic=run.topic,
            question=run.question,
            window_start=run.window_start,
            window_end=run.window_end,
            status=run.status,
            total_input_tokens=totals["total_input_tokens"],
            total_output_tokens=totals["total_output_tokens"],
            estimated_cost_usd=str(totals["estimated_cost_usd"]),
            report_id=self._repo.report_by_run.get(run_id),
            config_snapshot=run.config_snapshot,
            steps=steps,
        )

    async def create_monthly_run(
        self, month: str, config_snapshot: dict[str, Any]
    ) -> tuple[RunDetailDTO, bool]:
        win_start, win_end = month_window(month)
        key = f"monthly-{month}"
        rec, created = self._repo.create_run(
            run_type=RunType.MONTHLY.value,
            slug=key,
            topic=f"{month} 健康AI五情月报（华润三九视角）",
            question=f"分析 {win_start} 至 {win_end} 健康AI五情公开变化。",
            window_start=win_start,
            window_end=win_end,
            idempotency_key=key,
            config_snapshot=config_snapshot,
        )
        return self._run_detail(rec.id), created

    async def create_special_run(
        self,
        *,
        topic: str,
        question: str,
        window_start: date,
        window_end: date,
        config_snapshot: dict[str, Any],
        feishu_context: dict[str, Any] | None = None,
    ) -> RunDetailDTO:
        slug = f"special-{window_end.strftime('%Y%m%d')}-{secrets.token_hex(3)}"
        rec, _ = self._repo.create_run(
            run_type=RunType.SPECIAL.value,
            slug=slug,
            topic=topic,
            question=question,
            window_start=window_start,
            window_end=window_end,
            idempotency_key=slug,
            config_snapshot=config_snapshot,
        )
        return self._run_detail(rec.id)

    async def list_runs(self, *, status: str | None = None) -> list[RunSummaryDTO]:
        out: list[RunSummaryDTO] = []
        for rid in sorted(self._repo.runs.keys(), reverse=True):
            run = self._repo.runs[rid]
            if status and run.status != status:
                continue
            totals = self._repo.run_totals[rid]
            out.append(
                RunSummaryDTO(
                    id=run.id,
                    run_type=run.run_type,
                    slug=run.slug,
                    topic=run.topic,
                    window_start=run.window_start,
                    window_end=run.window_end,
                    status=run.status,
                    total_input_tokens=totals["total_input_tokens"],
                    total_output_tokens=totals["total_output_tokens"],
                    estimated_cost_usd=str(totals["estimated_cost_usd"]),
                    report_id=self._repo.report_by_run.get(rid),
                )
            )
        return out

    async def get_run_detail(self, run_id: int) -> RunDetailDTO:
        if run_id not in self._repo.runs:
            raise NotFoundError(f"Run {run_id} not found.")
        return self._run_detail(run_id)

    def _admin_report_dto(self, report_id: int) -> ReportAdminDetailDTO:
        rep = self._repo.reports.get(report_id)
        if rep is None:
            raise NotFoundError(f"Report {report_id} not found.")
        run = self._repo.runs[rep.run_id]
        return ReportAdminDetailDTO(
            id=rep.id,
            run_id=rep.run_id,
            slug=run.slug,
            status=rep.status,
            title=rep.title,
            summary=rep.summary,
            draft_markdown=rep.draft_markdown,
            draft_version=rep.draft_version,
            published_markdown=rep.published_markdown,
            published_version=rep.published_version,
            published_at=rep.published_at,
            review_note=rep.review_note,
            wiki_sync_status=rep.wiki_sync_status,
            wiki_sync_error=None,
            findings=[
                FindingAdminDTO(
                    id=f.id,
                    perspective=f.perspective,
                    statement=f.statement,
                    analysis=f.analysis,
                    impact_level=f.impact_level,
                    confidence=f.confidence,
                    evidence_ids=f.evidence_ids,
                    gate_passed=f.gate_passed,
                    gate_reason=f.gate_reason,
                )
                for f in self._repo.findings.get(rep.run_id, [])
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
                for e in self._repo.evidences.get(rep.run_id, [])
            ],
        )

    async def get_admin_report(self, report_id: int) -> ReportAdminDetailDTO:
        return self._admin_report_dto(report_id)

    async def save_draft(
        self, report_id: int, *, markdown: str, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO:
        rep = self._repo.reports.get(report_id)
        if rep is None:
            raise NotFoundError(f"Report {report_id} not found.")
        if rep.draft_version != expected_version:
            raise ConflictError("Draft version conflict.")
        rep.draft_markdown = markdown
        rep.draft_version += 1
        self._repo.audit_logs.append(
            {"actor_id": actor.actor_id, "action": "save_draft", "target_id": str(report_id)}
        )
        return self._admin_report_dto(report_id)

    async def publish_report(
        self, report_id: int, *, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO:
        self._repo.publish_report(report_id, expected_version, actor.actor_id)
        return self._admin_report_dto(report_id)

    async def reject_report(
        self, report_id: int, *, note: str, expected_version: int, actor: Actor
    ) -> ReportAdminDetailDTO:
        rep = self._repo.reports.get(report_id)
        if rep is None:
            raise NotFoundError(f"Report {report_id} not found.")
        if rep.draft_version != expected_version:
            raise ConflictError("Draft version conflict.")
        rep.status = ReportStatus.REJECTED.value
        rep.review_note = note
        self._repo.runs[rep.run_id].status = RunStatus.REJECTED.value
        self._repo.audit_logs.append(
            {"actor_id": actor.actor_id, "action": "reject", "target_id": str(report_id)}
        )
        return self._admin_report_dto(report_id)

    async def list_published_reports(
        self, *, run_type: str | None = None
    ) -> list[PublicReportSummary]:
        items: list[PublicReportSummary] = []
        for rep in self._repo.reports.values():
            if rep.status != ReportStatus.PUBLISHED.value:
                continue
            run = self._repo.runs[rep.run_id]
            if run_type and run.run_type != run_type:
                continue
            items.append(
                PublicReportSummary(
                    slug=run.slug,
                    title=rep.title,
                    run_type=run.run_type,
                    window_start=run.window_start,
                    window_end=run.window_end,
                    published_at=rep.published_at,
                    summary=rep.summary,
                )
            )
        return items

    async def get_published_report_by_slug(self, slug: str) -> PublicReportDetail:
        run_id = self._repo.slug_index.get(slug)
        if run_id is None:
            raise NotFoundError(f"Published report {slug!r} not found.")
        rep_id = self._repo.report_by_run.get(run_id)
        if rep_id is None:
            raise NotFoundError(f"Published report {slug!r} not found.")
        rep = self._repo.reports[rep_id]
        if rep.status != ReportStatus.PUBLISHED.value:
            raise NotFoundError(f"Published report {slug!r} not found.")
        run = self._repo.runs[run_id]
        passed_ev_ids = {
            eid
            for f in self._repo.findings.get(run_id, [])
            if f.gate_passed
            for eid in f.evidence_ids
        }
        seen_urls: set[str] = set()
        sources: list[PublicSourceItem] = []
        for e in self._repo.evidences.get(run_id, []):
            if e.id not in passed_ev_ids or e.url in seen_urls:
                continue
            seen_urls.add(e.url)
            sources.append(
                PublicSourceItem(
                    url=e.url,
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


def build_fake_html_fetcher(
    date_overrides: dict[str, str | None] | None = None,
):
    """Returns an async fetcher serving realistic Chinese HTML pages per URL."""
    overrides = date_overrides or {}

    async def _fetch(url: str) -> FetchedDoc:
        pub_str = overrides.get(url, "2026年11月15日")
        date_line = f"<p>发布日期：{pub_str}</p>" if pub_str else ""
        html = (
            '<!doctype html><html lang="zh-CN"><head><title>健康AI情报原文</title></head>'
            "<body><article>"
            f"<h1>健康AI行业重要动态：{url}</h1>"
            f"{date_line}"
            f"<p>在研究窗口内（{pub_str or '近期'}），针对 {url} 的权威公开披露显示，"
            "健康AI在医疗合规落地、临床效率提升与商业化闭环方面取得实质性进展。</p>"
            "<p>公开资料表明，相关政策与企业实践持续推动诊疗智能化升级，"
            "对华润三九公开健康管理生态具有参考价值。</p>"
            "</article></body></html>"
        )
        return FetchedDoc(
            url=url,
            final_url=url,
            content_type="text/html",
            is_pdf=False,
            raw_bytes=html.encode("utf-8"),
        )

    return _fetch


class FakeLLMClient:
    """Deterministic LLM double supporting reflection, citation-repair, and gate-rejection tests."""

    def __init__(
        self,
        *,
        bad_citation_once_for: set[str] | None = None,
        reject_perspectives_in_gate: set[str] | None = None,
        trigger_reflection_for: set[str] | None = None,
    ) -> None:
        self.bad_citation_once_for = set(bad_citation_once_for or ())
        self.reject_perspectives_in_gate = set(reject_perspectives_in_gate or ())
        self.trigger_reflection_for = set(trigger_reflection_for or ())
        self.calls: list[str] = []

    async def complete_json(
        self,
        model: str,
        messages: list[dict[str, Any]],
        schema: type[T],
    ) -> tuple[T, Usage]:
        self.calls.append(schema.__name__)
        usage = Usage(
            model=model,
            input_tokens=300,
            output_tokens=150,
            latency_ms=15,
            estimated_cost_usd=estimate_cost_usd(model, 300, 150),
        )

        if schema is FigureInsightOutput:
            out = FigureInsightOutput(
                is_meaningful_chart=True,
                title="2026年健康AI市场规模预测",
                summary="图表显示2026年中国健康AI临床辅助诊疗市场规模同比增长38%至215亿元。",
                key_metrics=["2026市场规模215亿元", "同比增长38%"],
            )
            return out, usage  # type: ignore[return-value]

        if schema is PlanOutput:
            out = PlanOutput(
                topic_summary="2026年11月健康AI五情月报规划",
                perspectives=[
                    PerspectivePlan(
                        perspective=s.value,
                        focus_questions=[f"{s.value}核心变化是什么？"],
                        search_queries=[f"{s.value} 健康AI 2026年11月"],
                    )
                    for s in PERSPECTIVE_STEPS
                ],
            )
            return out, usage  # type: ignore[return-value]

        if schema is GapReflectionOutput:
            payload = json.loads(messages[-1]["content"])
            persp = payload["perspective"]
            if persp in self.trigger_reflection_for:
                out = GapReflectionOutput(
                    sufficient=False,
                    missing_aspects=[f"{persp}缺少细则数据"],
                    follow_up_queries=[f"FOLLOWUP {persp} 2026年11月"],
                )
            else:
                out = GapReflectionOutput(sufficient=True, missing_aspects=[], follow_up_queries=[])
            return out, usage  # type: ignore[return-value]

        if schema is PerspectiveDraftOutput:
            payload = json.loads(messages[-1]["content"])
            persp = payload["perspective"]
            if persp in self.bad_citation_once_for:
                self.bad_citation_once_for.remove(persp)
                bad = PerspectiveDraftOutput(
                    findings=[
                        DraftFinding(
                            statement=f"{persp}核心进展结论（触发自修复测试）",
                            analysis="该结论故意使用越界引文编号测试局部自修复。",
                            confidence=0.8,
                            citations=[CitationRef(source_index=0, excerpt_index=999)],
                        )
                    ]
                )
                return bad, usage  # type: ignore[return-value]

            good = PerspectiveDraftOutput(
                findings=[
                    DraftFinding(
                        statement=f"{persp}在2026年11月出现关键健康AI进展",
                        analysis=f"基于公开信源对{persp}维度的战略研判及华润三九对标启示。",
                        confidence=0.88,
                        citations=[CitationRef(source_index=0, excerpt_index=0)],
                    )
                ]
            )
            return good, usage  # type: ignore[return-value]

        if schema is SemanticGateOutput:
            payload = json.loads(messages[-1]["content"])
            verdicts = []
            for cand in payload["candidates"]:
                passed = cand["perspective"] not in self.reject_perspectives_in_gate
                verdicts.append(
                    GateVerdict(
                        finding_index=cand["finding_index"],
                        passed=passed,
                        reason="evidence supports claim" if passed else "simulated rejection",
                    )
                )
            return SemanticGateOutput(verdicts=verdicts), usage  # type: ignore[return-value]

        if schema is SynthesisOutput:
            out = SynthesisOutput(
                title="九脉健康AI五情月报（2026年11月）",
                summary="覆盖政、行、竞、客、我（华润三九公开对标）五个维度的月度健康AI核心动态。",
                body_markdown=(
                    "# 九脉健康AI五情月报（2026年11月）\n\n"
                    "## 政情\n国家医保局发布健康AI收费规范 [1]。\n\n"
                    "## 行情\n行业投融资聚焦合规临床落地 [2]。\n\n"
                    "## 竞情\n头部厂商加快医疗大模型迭代 [3]。\n\n"
                    "## 客情\n三甲医院AI影像招标放量 [4]。\n\n"
                    "## 我情（华润三九公开对标）\n华润三九公开披露持续推进数智健康生态 [5]。"
                ),
            )
            return out, usage  # type: ignore[return-value]

        raise AssertionError(f"Unhandled schema: {schema}")
