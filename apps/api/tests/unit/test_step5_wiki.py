"""Offline unit tests for Step 5: Wiki compilation, same-entity lint, overwrite sync, memory."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import TypeVar

import pytest
from pydantic import BaseModel

from app.db.enums import ClaimStatus, ConflictType, EntityKind, WikiSyncStatus
from app.llm.usage import Usage, estimate_cost_usd
from app.schemas.llm_io import (
    ClaimLintRelation,
    EntityLintOutput,
    ExtractedWikiClaim,
    WikiCompileOutput,
)
from app.wiki.service import WikiService
from app.wiki.store import (
    IncomingClaimSpec,
    LintAction,
    PublishedReportSnapshot,
    RefAnchor,
    TimelineClaimView,
    TimelineConflictView,
    TimelineEntityView,
    WikiClaimRecord,
    WikiEntityRecord,
    WikiMemoryContext,
    WikiSyncResult,
    make_entity_slug,
)

T = TypeVar("T", bound=BaseModel)


@dataclass
class _MemEntity:
    id: int
    kind: str
    canonical_name: str
    slug: str
    aliases: list[str]
    summary: str


@dataclass
class _MemClaim:
    id: int
    entity_id: int
    perspective: str
    claim_text: str
    metric_json: dict | None
    valid_from: date
    valid_to: date | None
    status: str
    previous_status: str | None
    source_run_id: int
    source_published_version: int
    evidence_id: int | None
    superseded_by_id: int | None


@dataclass
class _MemConflict:
    id: int
    entity_id: int
    claim_a_id: int
    claim_b_id: int
    conflict_type: str
    summary: str
    resolved: bool


class InMemoryWikiRepository:
    def __init__(self) -> None:
        self.snapshots: dict[int, PublishedReportSnapshot] = {}
        self.sync_status: dict[int, tuple[str, str | None]] = {}
        self.entities: dict[int, _MemEntity] = {}
        self.claims: dict[int, _MemClaim] = {}
        self.conflicts: dict[int, _MemConflict] = {}
        self._eid = 1
        self._cid = 1
        self._cfid = 1

    async def get_published_report_snapshot(self, report_id: int) -> PublishedReportSnapshot:
        return self.snapshots[report_id]

    async def set_wiki_sync_status(
        self, report_id: int, status: str, *, error: str | None = None
    ) -> None:
        self.sync_status[report_id] = (status, error)

    async def list_entities(self) -> list[WikiEntityRecord]:
        return [
            WikiEntityRecord(
                id=e.id,
                kind=e.kind,
                canonical_name=e.canonical_name,
                slug=e.slug,
                aliases=list(e.aliases),
                summary=e.summary,
            )
            for e in self.entities.values()
        ]

    async def list_active_claims_for_entity(
        self, entity_id: int, *, exclude_run_id: int
    ) -> list[WikiClaimRecord]:
        live = {
            ClaimStatus.ACTIVE.value,
            ClaimStatus.DRAFT_OPINION.value,
            ClaimStatus.DISPUTED.value,
        }
        this_run_ids = {
            cid
            for cid, c in self.claims.items()
            if c.entity_id == entity_id and c.source_run_id == exclude_run_id
        }
        return [
            WikiClaimRecord(
                id=c.id,
                entity_id=c.entity_id,
                perspective=c.perspective,
                claim_text=c.claim_text,
                metric_json=c.metric_json,
                valid_from=c.valid_from,
                valid_to=None if c.superseded_by_id in this_run_ids else c.valid_to,
                status=(
                    (c.previous_status or ClaimStatus.ACTIVE.value)
                    if c.superseded_by_id in this_run_ids
                    else c.status
                ),
                source_run_id=c.source_run_id,
                source_published_version=c.source_published_version,
                evidence_id=c.evidence_id,
                superseded_by_id=(
                    None if c.superseded_by_id in this_run_ids else c.superseded_by_id
                ),
            )
            for c in self.claims.values()
            if c.entity_id == entity_id
            and c.source_run_id != exclude_run_id
            and (c.status in live or c.superseded_by_id in this_run_ids)
        ]

    def _rollback_run(self, run_id: int) -> None:
        old_ids = {cid for cid, c in self.claims.items() if c.source_run_id == run_id}
        if not old_ids:
            return
        for c in self.claims.values():
            if c.superseded_by_id in old_ids and c.source_run_id != run_id:
                c.superseded_by_id = None
                c.valid_to = None
                c.status = c.previous_status or ClaimStatus.ACTIVE.value
                c.previous_status = None
        del_cf = [
            cfid
            for cfid, cf in self.conflicts.items()
            if cf.claim_a_id in old_ids or cf.claim_b_id in old_ids
        ]
        for cfid in del_cf:
            del self.conflicts[cfid]
        for c in self.claims.values():
            if c.source_run_id != run_id and c.status == ClaimStatus.DISPUTED.value:
                still_open = any(
                    not cf.resolved and (cf.claim_a_id == c.id or cf.claim_b_id == c.id)
                    for cf in self.conflicts.values()
                )
                if not still_open:
                    c.status = c.previous_status or ClaimStatus.ACTIVE.value
                    c.previous_status = None
        for cid in old_ids:
            del self.claims[cid]

    async def apply_compiled_run(
        self,
        *,
        report_id: int,
        run_id: int,
        published_version: int,
        incoming_claims: list[IncomingClaimSpec],
        lint_actions: list[LintAction],
    ) -> WikiSyncResult:
        self._rollback_run(run_id)
        dup_idxs = {a.new_claim_index for a in lint_actions if a.relation == "DUPLICATE"}
        by_slug = {e.slug: e for e in self.entities.values()}
        touched: set[int] = set()
        inserted: dict[int, _MemClaim] = {}

        for idx, spec in enumerate(incoming_claims):
            if idx in dup_idxs:
                continue
            ent = self.entities.get(spec.existing_entity_id or -1)
            if ent is None:
                slug = make_entity_slug(spec.entity_kind, spec.canonical_name)
                ent = by_slug.get(slug)
                if ent is None:
                    ent = _MemEntity(
                        id=self._eid,
                        kind=spec.entity_kind,
                        canonical_name=spec.canonical_name,
                        slug=slug,
                        aliases=list(spec.aliases),
                        summary=spec.entity_summary,
                    )
                    self._eid += 1
                    self.entities[ent.id] = ent
                    by_slug[slug] = ent
            ent.aliases = [
                a
                for a in dict.fromkeys([*ent.aliases, *spec.aliases])
                if a and a != ent.canonical_name
            ]
            if not ent.summary.strip() and spec.entity_summary.strip():
                ent.summary = spec.entity_summary.strip()
            touched.add(ent.id)

            claim = _MemClaim(
                id=self._cid,
                entity_id=ent.id,
                perspective=spec.perspective,
                claim_text=spec.claim_text,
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
            self._cid += 1
            self.claims[claim.id] = claim
            inserted[idx] = claim

        superseded = 0
        conflicts = 0
        for act in lint_actions:
            if act.relation == "DUPLICATE":
                continue
            new_c = inserted.get(act.new_claim_index)
            old_c = self.claims.get(act.existing_claim_id)
            if new_c is None or old_c is None or old_c.entity_id != new_c.entity_id:
                continue
            if act.relation in (ConflictType.POLICY_UPDATE.value, ConflictType.METRIC_CHANGE.value):
                earlier, later = (
                    (old_c, new_c) if new_c.valid_from >= old_c.valid_from else (new_c, old_c)
                )
                earlier.previous_status = earlier.status
                earlier.status = ClaimStatus.SUPERSEDED.value
                earlier.valid_to = later.valid_from
                earlier.superseded_by_id = later.id
                superseded += 1
                self.conflicts[self._cfid] = _MemConflict(
                    id=self._cfid,
                    entity_id=new_c.entity_id,
                    claim_a_id=earlier.id,
                    claim_b_id=later.id,
                    conflict_type=act.relation,
                    summary=act.summary,
                    resolved=True,
                )
                self._cfid += 1
                conflicts += 1
            elif act.relation == ConflictType.CONTRADICTION.value:
                old_c.previous_status = old_c.status
                old_c.status = ClaimStatus.DISPUTED.value
                new_c.previous_status = new_c.status
                new_c.status = ClaimStatus.DISPUTED.value
                self.conflicts[self._cfid] = _MemConflict(
                    id=self._cfid,
                    entity_id=new_c.entity_id,
                    claim_a_id=old_c.id,
                    claim_b_id=new_c.id,
                    conflict_type=ConflictType.CONTRADICTION.value,
                    summary=act.summary,
                    resolved=False,
                )
                self._cfid += 1
                conflicts += 1

        self.sync_status[report_id] = (WikiSyncStatus.SUCCESS.value, None)
        return WikiSyncResult(
            report_id=report_id,
            run_id=run_id,
            published_version=published_version,
            entities_touched=len(touched),
            claims_inserted=len(inserted),
            claims_superseded=superseded,
            conflicts_recorded=conflicts,
        )

    async def get_public_timeline(self, *, kind: str | None = None) -> list[TimelineEntityView]:
        out: list[TimelineEntityView] = []
        for ent in self.entities.values():
            if kind and ent.kind != kind:
                continue
            claims = [
                TimelineClaimView(
                    id=c.id,
                    perspective=c.perspective,
                    claim_text=c.claim_text,
                    metric_json=c.metric_json,
                    valid_from=c.valid_from,
                    valid_to=c.valid_to,
                    status=c.status,
                    superseded_by_id=c.superseded_by_id,
                    source_slug=f"monthly-run-{c.source_run_id}",
                    source_report_title="月报",
                    evidence_url=None,
                )
                for c in self.claims.values()
                if c.entity_id == ent.id
            ]
            cfs = [
                TimelineConflictView(
                    id=cf.id,
                    claim_a_id=cf.claim_a_id,
                    claim_b_id=cf.claim_b_id,
                    conflict_type=cf.conflict_type,
                    summary=cf.summary,
                    resolved=cf.resolved,
                )
                for cf in self.conflicts.values()
                if cf.entity_id == ent.id
            ]
            out.append(
                TimelineEntityView(
                    id=ent.id,
                    kind=ent.kind,
                    canonical_name=ent.canonical_name,
                    slug=ent.slug,
                    aliases=ent.aliases,
                    summary=ent.summary,
                    claims=claims,
                    conflicts=cfs,
                )
            )
        return out

    async def get_memory_context(self, *, max_entities: int = 15) -> WikiMemoryContext:
        timeline = await self.get_public_timeline()
        active = []
        unresolved = []
        for e in timeline[:max_entities]:
            live = [c for c in e.claims if c.status != ClaimStatus.SUPERSEDED.value]
            if live:
                active.append({"kind": e.kind, "name": e.canonical_name, "count": len(live)})
            for cf in e.conflicts:
                if not cf.resolved:
                    unresolved.append({"entity": e.canonical_name, "summary": cf.summary})
        return WikiMemoryContext(active_entities=active, unresolved_conflicts=unresolved)


@dataclass
class _ScriptedWikiLLM:
    compile_responses: list[WikiCompileOutput] = field(default_factory=list)
    lint_responses: list[EntityLintOutput] = field(default_factory=list)
    lint_entity_names: list[str] = field(default_factory=list)

    async def complete_json(
        self, model: str, messages: list[dict[str, str]], schema: type[T]
    ) -> tuple[T, Usage]:
        usage = Usage(model, 200, 100, 10, estimate_cost_usd(model, 200, 100))
        if schema is WikiCompileOutput:
            return self.compile_responses.pop(0), usage  # type: ignore[return-value]
        if schema is EntityLintOutput:
            payload = json.loads(messages[-1]["content"])
            self.lint_entity_names.append(payload["entity"]["canonical_name"])
            return self.lint_responses.pop(0), usage  # type: ignore[return-value]
        raise AssertionError(f"Unexpected schema {schema}")


@pytest.mark.asyncio
async def test_policy_evolution_contradiction_and_overwrite_republish_rollback() -> None:
    repo = InMemoryWikiRepository()
    # Month 1 (2026-10): Policy DRAFT_OPINION + Competitor metric
    repo.snapshots[1] = PublishedReportSnapshot(
        report_id=1,
        run_id=10,
        slug="monthly-2026-10",
        topic="2026-10 健康AI月报",
        window_start=date(2026, 10, 1),
        window_end=date(2026, 10, 31),
        published_version=1,
        published_markdown=(
            "药监局发布AI医疗器械注册指导原则征求意见稿 [1]；讯飞医疗覆盖30万医生 [2]。"
        ),
        ref_anchors=[
            RefAnchor(
                1,
                101,
                "https://nmpa.gov.cn/1",
                "指导原则征求意见稿",
                "NMPA",
                date(2026, 10, 8),
                "原文1",
            ),
            RefAnchor(
                2, 102, "https://news.cn/2", "讯飞动态", "新华网", date(2026, 10, 20), "原文2"
            ),
        ],
        text_model="deepseek-v4-pro",
        fast_model="deepseek-flash",
    )

    llm = _ScriptedWikiLLM(
        compile_responses=[
            WikiCompileOutput(
                claims=[
                    ExtractedWikiClaim(
                        existing_entity_id=None,
                        entity_kind=EntityKind.POLICY,
                        canonical_name="人工智能医疗器械注册审查指导原则",
                        aliases=["AI医疗器械注册原则"],
                        entity_summary="药监局AI医疗器械审评规范",
                        perspective="POLITICS",
                        claim_text="药监局发布2026修订版征求意见稿",
                        valid_from=date(2026, 10, 8),
                        status="DRAFT_OPINION",
                        ref_numbers=[1],
                    ),
                    ExtractedWikiClaim(
                        existing_entity_id=None,
                        entity_kind=EntityKind.COMPETITOR,
                        canonical_name="讯飞医疗",
                        aliases=["科大讯飞医疗"],
                        entity_summary="头部医疗AI厂商",
                        perspective="COMPETITOR",
                        claim_text="讯飞医疗服务全国30万医生",
                        metric_json={"doctors": 300000},
                        valid_from=date(2026, 10, 20),
                        status="ACTIVE",
                        ref_numbers=[2],
                    ),
                ]
            ),
            # Month 2 v1: Policy upgraded to ACTIVE + Contradiction on iFlytek (using alias!)
            WikiCompileOutput(
                claims=[
                    ExtractedWikiClaim(
                        existing_entity_id=1,
                        entity_kind=EntityKind.POLICY,
                        canonical_name="人工智能医疗器械注册审查指导原则",
                        aliases=[],
                        entity_summary="药监局AI医疗器械审评规范",
                        perspective="POLITICS",
                        claim_text="药监局正式发布AI医疗器械注册审查指导原则",
                        valid_from=date(2026, 11, 15),
                        status="ACTIVE",
                        ref_numbers=[1],
                    ),
                    ExtractedWikiClaim(
                        existing_entity_id=None,  # tests alias resolution back to entity 2!
                        entity_kind=EntityKind.COMPETITOR,
                        canonical_name="科大讯飞医疗",
                        aliases=[],
                        entity_summary="头部医疗AI厂商",
                        perspective="COMPETITOR",
                        claim_text="第三方报道称讯飞医疗覆盖仅20万医生",
                        metric_json={"doctors": 200000},
                        valid_from=date(2026, 11, 18),
                        status="ACTIVE",
                        ref_numbers=[2],
                    ),
                ]
            ),
            # Month 2 v2 (overwrite republish): admin removed disputed iFlytek claim
            WikiCompileOutput(
                claims=[
                    ExtractedWikiClaim(
                        existing_entity_id=1,
                        entity_kind=EntityKind.POLICY,
                        canonical_name="人工智能医疗器械注册审查指导原则",
                        aliases=[],
                        entity_summary="药监局AI医疗器械审评规范",
                        perspective="POLITICS",
                        claim_text="药监局正式发布AI医疗器械注册审查指导原则（订正稿）",
                        valid_from=date(2026, 11, 15),
                        status="ACTIVE",
                        ref_numbers=[1],
                    ),
                ]
            ),
        ],
        lint_responses=[
            # Lint for entity 1 (policy) + cross-entity ID 2 (must be ignored!)
            EntityLintOutput(
                relations=[
                    ClaimLintRelation(
                        new_claim_index=0,
                        existing_claim_id=1,
                        relation="POLICY_UPDATE",
                        summary="由征求意见稿升级为正式发布",
                    ),
                    ClaimLintRelation(
                        new_claim_index=0,
                        existing_claim_id=2,  # belongs to entity 2 -> must be dropped!
                        relation="POLICY_UPDATE",
                        summary="cross-entity collateral damage attempt",
                    ),
                ]
            ),
            # Lint for entity 2 (iFlytek): CONTRADICTION
            EntityLintOutput(
                relations=[
                    ClaimLintRelation(
                        new_claim_index=1,
                        existing_claim_id=2,
                        relation="CONTRADICTION",
                        summary="医生覆盖数 30万 vs 20万 口径冲突",
                    )
                ]
            ),
            # Lint for Month 2 v2 (only entity 1)
            EntityLintOutput(
                relations=[
                    ClaimLintRelation(
                        new_claim_index=0,
                        existing_claim_id=1,
                        relation="POLICY_UPDATE",
                        summary="由征求意见稿升级为正式发布（订正）",
                    )
                ]
            ),
        ],
    )

    svc = WikiService(repo=repo, llm=llm)

    # Sync Month 1
    res1 = await svc.sync_report(1)
    assert res1.entities_touched == 2
    assert res1.claims_inserted == 2
    assert repo.claims[1].status == ClaimStatus.DRAFT_OPINION.value
    assert repo.claims[1].evidence_id == 101

    # Sync Month 2 v1
    repo.snapshots[2] = PublishedReportSnapshot(
        report_id=2,
        run_id=20,
        slug="monthly-2026-11",
        topic="2026-11 健康AI月报",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        published_version=1,
        published_markdown="正式发布 [1]；争议数据 [2]。",
        ref_anchors=[
            RefAnchor(
                1, 201, "https://nmpa.gov.cn/2", "正式发布", "NMPA", date(2026, 11, 15), "正式原文"
            ),
            RefAnchor(2, 202, "https://news.cn/3", "报道", "媒体", date(2026, 11, 18), "报道原文"),
        ],
        text_model="deepseek-v4-pro",
        fast_model="deepseek-flash",
    )
    res2 = await svc.sync_report(2)
    assert len(repo.entities) == 2  # alias '科大讯飞医疗' merged into existing '讯飞医疗'
    assert res2.claims_superseded == 1
    assert repo.claims[1].status == ClaimStatus.SUPERSEDED.value
    assert repo.claims[1].valid_to == date(2026, 11, 15)
    assert repo.claims[2].status == ClaimStatus.DISPUTED.value

    mem = await svc.load_memory_context()
    assert len(mem.unresolved_conflicts) == 1
    assert "口径冲突" in mem.unresolved_conflicts[0]["summary"]

    # Overwrite republish Month 2 v2 (admin removed disputed iFlytek item)
    repo.snapshots[2].published_version = 2
    res2_v2 = await svc.sync_report(2)
    assert res2_v2.claims_inserted == 1
    assert res2_v2.claims_superseded == 1
    # Month 1 iFlytek claim MUST be cleanly restored from DISPUTED back to ACTIVE!
    assert repo.claims[2].status == ClaimStatus.ACTIVE.value
    assert (await svc.load_memory_context()).unresolved_conflicts == []
    # Policy claim 1 remains cleanly SUPERSEDED by the new Month 2 v2 claim
    assert repo.claims[1].status == ClaimStatus.SUPERSEDED.value
    assert repo.claims[1].superseded_by_id in repo.claims


@pytest.mark.asyncio
async def test_entity_summary_is_not_overwritten_by_trailing_claim_in_same_batch() -> None:
    """Regression: multiple claims for one entity must keep the primary summary, not trailing."""
    repo = InMemoryWikiRepository()
    repo.snapshots[1] = PublishedReportSnapshot(
        report_id=1,
        run_id=10,
        slug="monthly-2026-11",
        topic="2026-11 健康AI月报",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        published_version=1,
        published_markdown="华润三九 AI 战略 [1]；招聘动态 [2]。",
        ref_anchors=[
            RefAnchor(
                1,
                101,
                "https://static.cninfo.com.cn/1.pdf",
                "投资者关系记录",
                "巨潮资讯",
                date(2026, 11, 26),
                "AI智数化列为十五五战略重点",
            ),
            RefAnchor(
                2,
                102,
                "https://example.com/jobs",
                "招聘快照",
                "第三方",
                date(2026, 11, 27),
                "招聘软件开发岗位",
            ),
        ],
        text_model="deepseek-v4-pro",
        fast_model="deepseek-flash",
    )
    llm = _ScriptedWikiLLM(
        compile_responses=[
            WikiCompileOutput(
                claims=[
                    ExtractedWikiClaim(
                        existing_entity_id=None,
                        entity_kind=EntityKind.SELF_BENCHMARK,
                        canonical_name="华润三九",
                        aliases=["华润三九医药"],
                        entity_summary="华润三九围绕“AI智数化建设”推进十五五战略与智能制造",
                        perspective="COMPANY",
                        claim_text="华润三九将AI智数化建设列为十五五战略重点。",
                        valid_from=date(2026, 11, 26),
                        status=ClaimStatus.ACTIVE,
                        ref_numbers=[1],
                    ),
                    ExtractedWikiClaim(
                        existing_entity_id=None,
                        entity_kind=EntityKind.SELF_BENCHMARK,
                        canonical_name="华润三九",
                        aliases=[],
                        entity_summary=(
                            "一条很长很长的尾部招聘摘要试图因为字数更长而覆盖华润三九主定位画像"
                        ),
                        perspective="COMPANY",
                        claim_text="第三方招聘快照显示数字化方向岗位需求。",
                        valid_from=date(2026, 11, 27),
                        status=ClaimStatus.ACTIVE,
                        ref_numbers=[2],
                    ),
                ]
            )
        ],
        lint_responses=[],
    )
    svc = WikiService(repo=repo, llm=llm)
    res = await svc.sync_report(1)
    assert res.entities_touched == 1
    assert res.claims_inserted == 2
    ent = next(iter(repo.entities.values()))
    assert ent.summary == "华润三九围绕“AI智数化建设”推进十五五战略与智能制造"


def test_six_entity_kinds_parse_cleanly() -> None:
    kinds = (
        "POLICY",
        "MARKET_TREND",
        "COMPETITOR",
        "CLINICAL_ADOPTION",
        "SELF_BENCHMARK",
        "TECH_TRACK",
    )
    for kind in kinds:
        item = ExtractedWikiClaim(
            entity_kind=kind,  # type: ignore[arg-type]
            canonical_name=f"测试实体-{kind}",
            perspective="MARKET",
            claim_text="这是一条合法的测试断言文本。",
        )
        assert item.entity_kind == EntityKind(kind)


@pytest.mark.asyncio
async def test_backfilling_older_historical_report_does_not_supersede_newer_claim() -> None:
    """Bi-temporal rule: backfilling July 2026 (100M) after Nov 2026 (150M) keeps Nov ACTIVE."""
    repo = InMemoryWikiRepository()
    # First ingest Nov 2026 report (1.5亿)
    repo.snapshots[1] = PublishedReportSnapshot(
        report_id=1,
        run_id=10,
        slug="monthly-2026-11",
        topic="2026-11 月报",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        published_version=1,
        published_markdown="截至2026年11月，蚂蚁阿福用户达1.5亿 [1]。",
        ref_anchors=[
            RefAnchor(
                1,
                101,
                "https://chinadaily.com.cn/nov",
                "11月报道",
                "媒体",
                date(2026, 11, 3),
                "1.5亿",
            )
        ],
        text_model="deepseek-v4-pro",
        fast_model="deepseek-flash",
    )
    # Then backfill July 2026 WAIC report (1亿)
    repo.snapshots[2] = PublishedReportSnapshot(
        report_id=2,
        run_id=20,
        slug="special-20260815-waic",
        topic="WAIC 2026 专题",
        window_start=date(2026, 7, 1),
        window_end=date(2026, 8, 15),
        published_version=1,
        published_markdown="WAIC 2026 期间蚂蚁阿福用户突破1亿 [1]。",
        ref_anchors=[
            RefAnchor(
                1, 201, "https://sohu.com/waic", "7月WAIC", "媒体", date(2026, 7, 17), "突破1亿"
            )
        ],
        text_model="deepseek-v4-pro",
        fast_model="deepseek-flash",
    )
    llm = _ScriptedWikiLLM(
        compile_responses=[
            WikiCompileOutput(
                claims=[
                    ExtractedWikiClaim(
                        existing_entity_id=None,
                        entity_kind=EntityKind.COMPETITOR,
                        canonical_name="蚂蚁阿福",
                        entity_summary="蚂蚁集团健康AI应用",
                        perspective="CUSTOMER",
                        claim_text="截至2026年11月，蚂蚁阿福服务1.5亿用户。",
                        metric_json={"users": 150000000},
                        valid_from=date(2026, 11, 3),
                        status=ClaimStatus.ACTIVE,
                        ref_numbers=[1],
                    )
                ]
            ),
            WikiCompileOutput(
                claims=[
                    ExtractedWikiClaim(
                        existing_entity_id=1,
                        entity_kind=EntityKind.COMPETITOR,
                        canonical_name="蚂蚁阿福",
                        entity_summary="蚂蚁集团健康AI应用",
                        perspective="COMPETITOR",
                        claim_text="2026年7月WAIC期间蚂蚁阿福用户突破1亿。",
                        metric_json={"users": 100000000},
                        valid_from=date(2026, 7, 17),
                        status=ClaimStatus.ACTIVE,
                        ref_numbers=[1],
                    )
                ]
            ),
        ],
        lint_responses=[
            EntityLintOutput(
                relations=[
                    ClaimLintRelation(
                        new_claim_index=0,
                        existing_claim_id=1,
                        relation="METRIC_CHANGE",
                        summary="蚂蚁阿福用户由7月1亿增至11月1.5亿",
                    )
                ]
            )
        ],
    )
    svc = WikiService(repo=repo, llm=llm)
    await svc.sync_report(1)
    await svc.sync_report(2)

    nov_claim = repo.claims[1]
    jul_claim = repo.claims[2]
    assert nov_claim.status == ClaimStatus.ACTIVE.value
    assert nov_claim.superseded_by_id is None
    assert jul_claim.status == ClaimStatus.SUPERSEDED.value
    assert jul_claim.superseded_by_id == nov_claim.id
    assert jul_claim.valid_to == date(2026, 11, 3)
