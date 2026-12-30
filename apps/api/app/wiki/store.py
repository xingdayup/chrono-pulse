"""Persistence repository for longitudinal Wiki entities, claims, conflicts, and memory."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import ConflictError, NotFoundError
from app.db.enums import ClaimStatus, ConflictType, ReportStatus, WikiSyncStatus
from app.db.models import (
    AuditLog,
    Evidence,
    Finding,
    KnowledgeClaim,
    KnowledgeConflict,
    KnowledgeEntity,
    Report,
    ResearchRun,
)
from app.retrieval.guards import canonicalize_url
from app.schemas.api import AdminConflictClaimDTO, AdminConflictDTO

_SLUG_SAFE_RE = re.compile(r"[^a-z0-9]+")


def make_entity_slug(kind: str, canonical_name: str) -> str:
    ascii_part = _SLUG_SAFE_RE.sub("-", canonical_name.lower()).strip("-")[:32]
    digest = hashlib.sha256(f"{kind}:{canonical_name.strip()}".encode()).hexdigest()[:10]
    prefix = kind.lower().replace("_", "-")
    return f"{prefix}-{ascii_part}-{digest}" if ascii_part else f"{prefix}-{digest}"


@dataclass(slots=True)
class RefAnchor:
    ref: int
    evidence_id: int
    url: str
    title: str
    publisher: str | None
    published_at: date | None
    quoted_text: str


@dataclass(slots=True)
class PublishedReportSnapshot:
    report_id: int
    run_id: int
    slug: str
    topic: str
    window_start: date
    window_end: date
    published_version: int
    published_markdown: str
    ref_anchors: list[RefAnchor]
    text_model: str
    fast_model: str


@dataclass(slots=True)
class WikiEntityRecord:
    id: int
    kind: str
    canonical_name: str
    slug: str
    aliases: list[str]
    summary: str


@dataclass(slots=True)
class WikiClaimRecord:
    id: int
    entity_id: int
    perspective: str
    claim_text: str
    metric_json: dict[str, Any] | None
    valid_from: date
    valid_to: date | None
    status: str
    source_run_id: int
    source_published_version: int
    evidence_id: int | None
    superseded_by_id: int | None


@dataclass(slots=True)
class IncomingClaimSpec:
    existing_entity_id: int | None
    entity_kind: str
    canonical_name: str
    aliases: list[str]
    entity_summary: str
    perspective: str
    claim_text: str
    metric_json: dict[str, Any] | None
    valid_from: date
    status: str
    evidence_id: int | None


@dataclass(slots=True)
class LintAction:
    new_claim_index: int
    existing_claim_id: int
    relation: str  # POLICY_UPDATE | METRIC_CHANGE | CONTRADICTION | DUPLICATE
    summary: str


@dataclass(slots=True)
class WikiSyncResult:
    report_id: int
    run_id: int
    published_version: int
    entities_touched: int
    claims_inserted: int
    claims_superseded: int
    conflicts_recorded: int


@dataclass(slots=True)
class TimelineClaimView:
    id: int
    perspective: str
    claim_text: str
    metric_json: dict[str, Any] | None
    valid_from: date
    valid_to: date | None
    status: str
    superseded_by_id: int | None
    source_slug: str
    source_report_title: str
    evidence_url: str | None


@dataclass(slots=True)
class TimelineConflictView:
    id: int
    claim_a_id: int
    claim_b_id: int
    conflict_type: str
    summary: str
    resolved: bool


@dataclass(slots=True)
class TimelineEntityView:
    id: int
    kind: str
    canonical_name: str
    slug: str
    aliases: list[str]
    summary: str
    claims: list[TimelineClaimView] = field(default_factory=list)
    conflicts: list[TimelineConflictView] = field(default_factory=list)


@dataclass(slots=True)
class WikiMemoryContext:
    active_entities: list[dict[str, Any]] = field(default_factory=list)
    unresolved_conflicts: list[dict[str, Any]] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.active_entities and not self.unresolved_conflicts

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "active_entities": self.active_entities,
            "unresolved_conflicts": self.unresolved_conflicts,
        }


class WikiRepository(Protocol):
    async def get_published_report_snapshot(self, report_id: int) -> PublishedReportSnapshot: ...
    async def set_wiki_sync_status(
        self, report_id: int, status: str, *, error: str | None = None
    ) -> None: ...
    async def list_entities(self) -> list[WikiEntityRecord]: ...
    async def list_active_claims_for_entity(
        self, entity_id: int, *, exclude_run_id: int
    ) -> list[WikiClaimRecord]: ...
    async def apply_compiled_run(
        self,
        *,
        report_id: int,
        run_id: int,
        published_version: int,
        incoming_claims: list[IncomingClaimSpec],
        lint_actions: list[LintAction],
    ) -> WikiSyncResult: ...
    async def get_public_timeline(self, *, kind: str | None = None) -> list[TimelineEntityView]: ...
    async def get_memory_context(self, *, max_entities: int = 15) -> WikiMemoryContext: ...
    async def list_admin_conflicts(
        self, *, resolved: bool | None = None
    ) -> list[AdminConflictDTO]: ...
    async def resolve_conflict(
        self,
        conflict_id: int,
        *,
        resolution: str,
        note: str,
        actor_id: str,
    ) -> AdminConflictDTO: ...


class PostgresWikiRepository:
    """Async PostgreSQL implementation of longitudinal Wiki with overwrite-safe rollback."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    async def get_published_report_snapshot(self, report_id: int) -> PublishedReportSnapshot:
        async with self._sf() as session:
            report = await session.get(Report, report_id)
            if report is None:
                raise NotFoundError(f"Report {report_id} not found.")
            if report.status != ReportStatus.PUBLISHED.value or not report.published_markdown:
                raise ConflictError(f"Report {report_id} must be PUBLISHED before Wiki sync.")
            run = await session.get(ResearchRun, report.run_id)
            assert run is not None

            passed_findings = (
                (
                    await session.execute(
                        select(Finding)
                        .where(Finding.run_id == run.id, Finding.gate_passed.is_(True))
                        .order_by(Finding.id)
                    )
                )
                .scalars()
                .all()
            )
            ev_rows = (
                (
                    await session.execute(
                        select(Evidence).where(Evidence.run_id == run.id).order_by(Evidence.id)
                    )
                )
                .scalars()
                .all()
            )
            ev_by_id = {e.id: e for e in ev_rows}

            # Mirror synthesis.py sequential ref numbering [1..N] by canonical URL
            seen_urls: set[str] = set()
            ref_anchors: list[RefAnchor] = []
            for f in passed_findings:
                for eid in f.evidence_ids or []:
                    ev = ev_by_id.get(eid)
                    if ev is None:
                        continue
                    canon = canonicalize_url(ev.url)
                    if canon in seen_urls:
                        continue
                    seen_urls.add(canon)
                    ref_anchors.append(
                        RefAnchor(
                            ref=len(ref_anchors) + 1,
                            evidence_id=ev.id,
                            url=canon,
                            title=ev.title,
                            publisher=ev.publisher,
                            published_at=ev.published_at,
                            quoted_text=ev.quoted_text,
                        )
                    )

            llm_cfg = (run.config_snapshot or {}).get("llm") or {}
            text_model = llm_cfg.get("text_model", "deepseek-v4-pro")
            fast_model = llm_cfg.get("fast_model") or llm_cfg.get("vision_model") or text_model

            return PublishedReportSnapshot(
                report_id=report.id,
                run_id=run.id,
                slug=run.slug,
                topic=run.topic,
                window_start=run.window_start,
                window_end=run.window_end,
                published_version=report.published_version,
                published_markdown=report.published_markdown,
                ref_anchors=ref_anchors,
                text_model=text_model,
                fast_model=fast_model,
            )

    async def set_wiki_sync_status(
        self, report_id: int, status: str, *, error: str | None = None
    ) -> None:
        async with self._sf() as session, session.begin():
            report = await session.get(Report, report_id)
            if report is None:
                return
            report.wiki_sync_status = status
            report.wiki_sync_error = error[:1000] if error else None

    async def list_entities(self) -> list[WikiEntityRecord]:
        async with self._sf() as session:
            rows = (
                (await session.execute(select(KnowledgeEntity).order_by(KnowledgeEntity.id)))
                .scalars()
                .all()
            )
            return [
                WikiEntityRecord(
                    id=e.id,
                    kind=e.kind,
                    canonical_name=e.canonical_name,
                    slug=e.slug,
                    aliases=list(e.aliases or []),
                    summary=e.summary,
                )
                for e in rows
            ]

    async def list_active_claims_for_entity(
        self, entity_id: int, *, exclude_run_id: int
    ) -> list[WikiClaimRecord]:
        live_statuses = (
            ClaimStatus.ACTIVE.value,
            ClaimStatus.DRAFT_OPINION.value,
            ClaimStatus.DISPUTED.value,
        )
        async with self._sf() as session:
            this_run_claim_ids = (
                (
                    await session.execute(
                        select(KnowledgeClaim.id).where(
                            KnowledgeClaim.entity_id == entity_id,
                            KnowledgeClaim.source_run_id == exclude_run_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            status_filter = KnowledgeClaim.status.in_(live_statuses)
            if this_run_claim_ids:
                status_filter = or_(
                    status_filter, KnowledgeClaim.superseded_by_id.in_(this_run_claim_ids)
                )

            rows = (
                (
                    await session.execute(
                        select(KnowledgeClaim)
                        .where(
                            KnowledgeClaim.entity_id == entity_id,
                            KnowledgeClaim.source_run_id != exclude_run_id,
                            status_filter,
                        )
                        .order_by(KnowledgeClaim.valid_from, KnowledgeClaim.id)
                    )
                )
                .scalars()
                .all()
            )
            this_run_set = set(this_run_claim_ids)
            return [
                WikiClaimRecord(
                    id=c.id,
                    entity_id=c.entity_id,
                    perspective=c.perspective,
                    claim_text=c.claim_text,
                    metric_json=c.metric_json,
                    valid_from=c.valid_from,
                    valid_to=None if c.superseded_by_id in this_run_set else c.valid_to,
                    status=(
                        (c.previous_status or ClaimStatus.ACTIVE.value)
                        if c.superseded_by_id in this_run_set
                        else c.status
                    ),
                    source_run_id=c.source_run_id,
                    source_published_version=c.source_published_version,
                    evidence_id=c.evidence_id,
                    superseded_by_id=(
                        None if c.superseded_by_id in this_run_set else c.superseded_by_id
                    ),
                )
                for c in rows
            ]

    async def _rollback_run_delta(self, session: AsyncSession, run_id: int) -> None:
        """Idempotently revert prior Wiki changes introduced by `run_id` before re-compiling."""
        old_claims = (
            (
                await session.execute(
                    select(KnowledgeClaim).where(KnowledgeClaim.source_run_id == run_id)
                )
            )
            .scalars()
            .all()
        )
        if not old_claims:
            return
        old_ids = [c.id for c in old_claims]

        # 1. Restore claims from OTHER runs that were superseded by this run's old claims
        superseded_others = (
            (
                await session.execute(
                    select(KnowledgeClaim).where(
                        KnowledgeClaim.superseded_by_id.in_(old_ids),
                        KnowledgeClaim.source_run_id != run_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for other in superseded_others:
            other.superseded_by_id = None
            other.valid_to = None
            other.status = other.previous_status or ClaimStatus.ACTIVE.value
            other.previous_status = None

        # 2. Find other-run claims involved in conflicts with this run's old claims
        related_conflicts = (
            (
                await session.execute(
                    select(KnowledgeConflict).where(
                        or_(
                            KnowledgeConflict.claim_a_id.in_(old_ids),
                            KnowledgeConflict.claim_b_id.in_(old_ids),
                        )
                    )
                )
            )
            .scalars()
            .all()
        )
        affected_other_ids: set[int] = set()
        for cf in related_conflicts:
            if cf.claim_a_id not in old_ids:
                affected_other_ids.add(cf.claim_a_id)
            if cf.claim_b_id not in old_ids:
                affected_other_ids.add(cf.claim_b_id)

        # 3. Delete conflicts touching this run's old claims
        await session.execute(
            delete(KnowledgeConflict).where(
                or_(
                    KnowledgeConflict.claim_a_id.in_(old_ids),
                    KnowledgeConflict.claim_b_id.in_(old_ids),
                )
            )
        )

        # 4. Restore DISPUTED on other-run claims if no unresolved conflict remains
        if affected_other_ids:
            others = (
                (
                    await session.execute(
                        select(KnowledgeClaim).where(
                            KnowledgeClaim.id.in_(list(affected_other_ids))
                        )
                    )
                )
                .scalars()
                .all()
            )
            for other in others:
                if other.status != ClaimStatus.DISPUTED.value:
                    continue
                remaining = (
                    await session.execute(
                        select(KnowledgeConflict.id).where(
                            KnowledgeConflict.resolved.is_(False),
                            or_(
                                KnowledgeConflict.claim_a_id == other.id,
                                KnowledgeConflict.claim_b_id == other.id,
                            ),
                        )
                    )
                ).first()
                if remaining is None:
                    other.status = other.previous_status or ClaimStatus.ACTIVE.value
                    other.previous_status = None

        # 5. Delete this run's old claims
        await session.execute(delete(KnowledgeClaim).where(KnowledgeClaim.id.in_(old_ids)))
        await session.flush()

    async def apply_compiled_run(
        self,
        *,
        report_id: int,
        run_id: int,
        published_version: int,
        incoming_claims: list[IncomingClaimSpec],
        lint_actions: list[LintAction],
    ) -> WikiSyncResult:
        duplicate_indices = {a.new_claim_index for a in lint_actions if a.relation == "DUPLICATE"}

        async with self._sf() as session, session.begin():
            await self._rollback_run_delta(session, run_id)

            # Resolve / upsert entities
            entities_by_id = {
                e.id: e for e in (await session.execute(select(KnowledgeEntity))).scalars().all()
            }
            entities_by_slug = {e.slug: e for e in entities_by_id.values()}
            touched_entity_ids: set[int] = set()
            inserted_claim_by_idx: dict[int, KnowledgeClaim] = {}

            for idx, spec in enumerate(incoming_claims):
                if idx in duplicate_indices:
                    continue

                entity: KnowledgeEntity | None = None
                if spec.existing_entity_id and spec.existing_entity_id in entities_by_id:
                    entity = entities_by_id[spec.existing_entity_id]
                else:
                    slug = make_entity_slug(spec.entity_kind, spec.canonical_name)
                    entity = entities_by_slug.get(slug)
                    if entity is None:
                        entity = KnowledgeEntity(
                            kind=spec.entity_kind,
                            canonical_name=spec.canonical_name.strip()[:256],
                            slug=slug,
                            aliases=list(
                                dict.fromkeys(a.strip() for a in spec.aliases if a.strip())
                            ),
                            summary=spec.entity_summary.strip(),
                        )
                        session.add(entity)
                        await session.flush()
                        entities_by_id[entity.id] = entity
                        entities_by_slug[entity.slug] = entity

                # Merge aliases; preserve existing non-empty summary so trailing or low-weight
                # claims in the same batch or later runs never overwrite the primary entity profile.
                merged_aliases = list(
                    dict.fromkeys(
                        [*(entity.aliases or []), *(a.strip() for a in spec.aliases if a.strip())]
                    )
                )
                entity.aliases = [a for a in merged_aliases if a != entity.canonical_name]
                if not (entity.summary or "").strip() and spec.entity_summary.strip():
                    entity.summary = spec.entity_summary.strip()
                touched_entity_ids.add(entity.id)

                claim = KnowledgeClaim(
                    entity_id=entity.id,
                    perspective=spec.perspective,
                    claim_text=spec.claim_text.strip(),
                    metric_json=spec.metric_json,
                    valid_from=spec.valid_from,
                    valid_to=None,
                    status=spec.status,
                    previous_status=None,
                    source_run_id=run_id,
                    source_published_version=published_version,
                    evidence_id=spec.evidence_id,
                    superseded_by_id=None,
                )
                session.add(claim)
                await session.flush()
                inserted_claim_by_idx[idx] = claim

            # Strictly verify entity_id equality on lint actions (anti-Graphiti #2315)
            superseded_count = 0
            conflicts_count = 0
            for action in lint_actions:
                if action.relation == "DUPLICATE":
                    continue
                new_claim = inserted_claim_by_idx.get(action.new_claim_index)
                if new_claim is None:
                    continue
                old_claim = await session.get(KnowledgeClaim, action.existing_claim_id)
                if old_claim is None or old_claim.entity_id != new_claim.entity_id:
                    continue
                if old_claim.source_run_id == run_id:
                    continue

                if action.relation in (
                    ConflictType.POLICY_UPDATE.value,
                    ConflictType.METRIC_CHANGE.value,
                ):
                    # Bi-temporal chronological rule: ONLY the chronologically earlier claim
                    # gets superseded by the later claim (safe when backfilling older reports).
                    if new_claim.valid_from >= old_claim.valid_from:
                        earlier, later = old_claim, new_claim
                    else:
                        earlier, later = new_claim, old_claim

                    if earlier.status != ClaimStatus.SUPERSEDED.value:
                        earlier.previous_status = earlier.status
                        earlier.status = ClaimStatus.SUPERSEDED.value
                        earlier.valid_to = later.valid_from
                        earlier.superseded_by_id = later.id
                        superseded_count += 1
                    session.add(
                        KnowledgeConflict(
                            entity_id=new_claim.entity_id,
                            claim_a_id=earlier.id,
                            claim_b_id=later.id,
                            conflict_type=action.relation,
                            summary=action.summary,
                            resolved=True,
                        )
                    )
                    conflicts_count += 1
                elif action.relation == ConflictType.CONTRADICTION.value:
                    if old_claim.status != ClaimStatus.DISPUTED.value:
                        old_claim.previous_status = old_claim.status
                        old_claim.status = ClaimStatus.DISPUTED.value
                    new_claim.previous_status = new_claim.status
                    new_claim.status = ClaimStatus.DISPUTED.value
                    session.add(
                        KnowledgeConflict(
                            entity_id=new_claim.entity_id,
                            claim_a_id=old_claim.id,
                            claim_b_id=new_claim.id,
                            conflict_type=ConflictType.CONTRADICTION.value,
                            summary=action.summary,
                            resolved=False,
                        )
                    )
                    conflicts_count += 1

            report = await session.get(Report, report_id)
            if report is not None:
                report.wiki_sync_status = WikiSyncStatus.SUCCESS.value
                report.wiki_sync_error = None

            return WikiSyncResult(
                report_id=report_id,
                run_id=run_id,
                published_version=published_version,
                entities_touched=len(touched_entity_ids),
                claims_inserted=len(inserted_claim_by_idx),
                claims_superseded=superseded_count,
                conflicts_recorded=conflicts_count,
            )

    async def get_public_timeline(self, *, kind: str | None = None) -> list[TimelineEntityView]:
        """Strictly return Wiki entities & claims backed by PUBLISHED reports only."""
        async with self._sf() as session:
            ent_stmt = select(KnowledgeEntity).order_by(KnowledgeEntity.kind, KnowledgeEntity.id)
            if kind:
                ent_stmt = ent_stmt.where(KnowledgeEntity.kind == kind)
            entities = (await session.execute(ent_stmt)).scalars().all()
            if not entities:
                return []

            ent_ids = [e.id for e in entities]
            # Hard boundary: join to Report where status == PUBLISHED
            claim_rows = (
                await session.execute(
                    select(KnowledgeClaim, ResearchRun.slug, Report.title, Evidence.url)
                    .join(ResearchRun, KnowledgeClaim.source_run_id == ResearchRun.id)
                    .join(Report, Report.run_id == ResearchRun.id)
                    .outerjoin(Evidence, KnowledgeClaim.evidence_id == Evidence.id)
                    .where(
                        KnowledgeClaim.entity_id.in_(ent_ids),
                        Report.status == ReportStatus.PUBLISHED.value,
                    )
                    .order_by(KnowledgeClaim.valid_from.desc(), KnowledgeClaim.id.desc())
                )
            ).all()

            claims_by_ent: dict[int, list[TimelineClaimView]] = {eid: [] for eid in ent_ids}
            visible_claim_ids: set[int] = set()
            for claim, slug, rep_title, ev_url in claim_rows:
                visible_claim_ids.add(claim.id)
                claims_by_ent[claim.entity_id].append(
                    TimelineClaimView(
                        id=claim.id,
                        perspective=claim.perspective,
                        claim_text=claim.claim_text,
                        metric_json=claim.metric_json,
                        valid_from=claim.valid_from,
                        valid_to=claim.valid_to,
                        status=claim.status,
                        superseded_by_id=claim.superseded_by_id,
                        source_slug=slug,
                        source_report_title=rep_title,
                        evidence_url=canonicalize_url(ev_url) if ev_url else None,
                    )
                )

            conflict_rows = (
                (
                    await session.execute(
                        select(KnowledgeConflict)
                        .where(KnowledgeConflict.entity_id.in_(ent_ids))
                        .order_by(KnowledgeConflict.id.desc())
                    )
                )
                .scalars()
                .all()
            )
            conflicts_by_ent: dict[int, list[TimelineConflictView]] = {eid: [] for eid in ent_ids}
            for cf in conflict_rows:
                if cf.claim_a_id in visible_claim_ids and cf.claim_b_id in visible_claim_ids:
                    conflicts_by_ent[cf.entity_id].append(
                        TimelineConflictView(
                            id=cf.id,
                            claim_a_id=cf.claim_a_id,
                            claim_b_id=cf.claim_b_id,
                            conflict_type=cf.conflict_type,
                            summary=cf.summary,
                            resolved=cf.resolved,
                        )
                    )

            out: list[TimelineEntityView] = []
            for ent in entities:
                ent_claims = claims_by_ent.get(ent.id) or []
                if not ent_claims:
                    continue
                out.append(
                    TimelineEntityView(
                        id=ent.id,
                        kind=ent.kind,
                        canonical_name=ent.canonical_name,
                        slug=ent.slug,
                        aliases=list(ent.aliases or []),
                        summary=ent.summary,
                        claims=ent_claims,
                        conflicts=conflicts_by_ent.get(ent.id) or [],
                    )
                )
            return out

    async def get_memory_context(self, *, max_entities: int = 15) -> WikiMemoryContext:
        """Load compact ACTIVE/DRAFT_OPINION entity facts and unresolved conflicts for PLAN."""
        timeline = await self.get_public_timeline()
        active_entities: list[dict[str, Any]] = []
        unresolved_conflicts: list[dict[str, Any]] = []

        live_statuses = {
            ClaimStatus.ACTIVE.value,
            ClaimStatus.DRAFT_OPINION.value,
            ClaimStatus.DISPUTED.value,
        }
        for ent in timeline[:max_entities]:
            live_claims = [c for c in ent.claims if c.status in live_statuses][:4]
            if live_claims:
                active_entities.append(
                    {
                        "kind": ent.kind,
                        "name": ent.canonical_name,
                        "claims": [
                            {
                                "status": c.status,
                                "valid_from": c.valid_from.isoformat(),
                                "text": c.claim_text,
                                "metric": c.metric_json,
                            }
                            for c in live_claims
                        ],
                    }
                )
            for cf in ent.conflicts:
                if not cf.resolved:
                    unresolved_conflicts.append(
                        {
                            "entity": ent.canonical_name,
                            "kind": ent.kind,
                            "type": cf.conflict_type,
                            "summary": cf.summary,
                        }
                    )

        return WikiMemoryContext(
            active_entities=active_entities,
            unresolved_conflicts=unresolved_conflicts[:10],
        )

    async def _build_admin_conflict_dto(
        self, session: AsyncSession, cf: KnowledgeConflict
    ) -> AdminConflictDTO:
        ent = await session.get(KnowledgeEntity, cf.entity_id)
        claim_a = await session.get(KnowledgeClaim, cf.claim_a_id)
        claim_b = await session.get(KnowledgeClaim, cf.claim_b_id)
        assert ent is not None and claim_a is not None and claim_b is not None

        async def _claim_dto(c: KnowledgeClaim) -> AdminConflictClaimDTO:
            run = await session.get(ResearchRun, c.source_run_id)
            rep = (
                await session.execute(select(Report).where(Report.run_id == c.source_run_id))
            ).scalar_one_or_none()
            ev = await session.get(Evidence, c.evidence_id) if c.evidence_id else None
            return AdminConflictClaimDTO(
                id=c.id,
                perspective=c.perspective,
                claim_text=c.claim_text,
                metric_json=c.metric_json,
                valid_from=c.valid_from,
                valid_to=c.valid_to,
                status=c.status,
                source_slug=run.slug if run else "",
                source_report_id=rep.id if rep else None,
                source_report_title=rep.title if rep else (run.topic if run else ""),
                evidence_url=canonicalize_url(ev.url) if ev else None,
            )

        return AdminConflictDTO(
            id=cf.id,
            entity_id=ent.id,
            entity_name=ent.canonical_name,
            entity_kind=ent.kind,
            conflict_type=cf.conflict_type,
            summary=cf.summary,
            resolved=cf.resolved,
            created_at=cf.created_at,
            claim_a=await _claim_dto(claim_a),
            claim_b=await _claim_dto(claim_b),
        )

    async def list_admin_conflicts(
        self, *, resolved: bool | None = None
    ) -> list[AdminConflictDTO]:
        async with self._sf() as session:
            stmt = select(KnowledgeConflict).order_by(
                KnowledgeConflict.resolved.asc(), KnowledgeConflict.id.desc()
            )
            if resolved is not None:
                stmt = stmt.where(KnowledgeConflict.resolved.is_(resolved))
            rows = (await session.execute(stmt)).scalars().all()
            return [await self._build_admin_conflict_dto(session, cf) for cf in rows]

    async def resolve_conflict(
        self,
        conflict_id: int,
        *,
        resolution: str,
        note: str,
        actor_id: str,
    ) -> AdminConflictDTO:
        async with self._sf() as session, session.begin():
            cf = (
                await session.execute(
                    select(KnowledgeConflict)
                    .where(KnowledgeConflict.id == conflict_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if cf is None:
                raise NotFoundError(f"Conflict {conflict_id} not found.")

            claim_a = await session.get(KnowledgeClaim, cf.claim_a_id)
            claim_b = await session.get(KnowledgeClaim, cf.claim_b_id)
            if claim_a is None or claim_b is None:
                raise NotFoundError(f"Claims for conflict {conflict_id} not found.")

            if resolution == "keep_a":
                claim_a.status = ClaimStatus.ACTIVE.value
                claim_a.valid_to = None
                claim_a.superseded_by_id = None
                claim_b.previous_status = claim_b.status
                claim_b.status = ClaimStatus.SUPERSEDED.value
                claim_b.superseded_by_id = claim_a.id
                claim_b.valid_to = (
                    claim_a.valid_from
                    if claim_a.valid_from >= claim_b.valid_from
                    else claim_b.valid_from
                )
            elif resolution == "keep_b":
                claim_b.status = ClaimStatus.ACTIVE.value
                claim_b.valid_to = None
                claim_b.superseded_by_id = None
                claim_a.previous_status = claim_a.status
                claim_a.status = ClaimStatus.SUPERSEDED.value
                claim_a.superseded_by_id = claim_b.id
                claim_a.valid_to = (
                    claim_b.valid_from
                    if claim_b.valid_from >= claim_a.valid_from
                    else claim_a.valid_from
                )
            else:  # keep_both
                for c, other_id in ((claim_a, claim_b.id), (claim_b, claim_a.id)):
                    if c.status in (ClaimStatus.DISPUTED.value, ClaimStatus.SUPERSEDED.value):
                        c.status = ClaimStatus.ACTIVE.value
                    if c.superseded_by_id == other_id:
                        c.superseded_by_id = None
                        c.valid_to = None

            cf.resolved = True
            clean_note = note.strip()
            if clean_note:
                cf.summary = f"{cf.summary.split('｜人工裁决：')[0]}｜人工裁决：{clean_note}"

            session.add(
                AuditLog(
                    actor_type="admin",
                    actor_id=actor_id,
                    action="resolve_conflict",
                    target_type="knowledge_conflict",
                    target_id=str(cf.id),
                    payload={"resolution": resolution, "note": clean_note},
                )
            )
            await session.flush()
            return await self._build_admin_conflict_dto(session, cf)
