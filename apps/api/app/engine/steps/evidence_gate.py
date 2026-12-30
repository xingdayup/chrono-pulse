"""Two-layer Evidence Gate: deterministic checks + independent semantic verification."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

from app.core.errors import StepExecutionError
from app.db.enums import PERSPECTIVE_STEPS, ErrorCategory, StepName
from app.engine.steps.plan import StepExecutionOutput
from app.engine.store import RunRecord, StoredEvidence, StoredFinding
from app.llm.deepseek import LLMClient
from app.llm.prompts import build_semantic_gate_messages
from app.llm.usage import sum_usages
from app.retrieval.policy import build_channel_policy
from app.schemas.llm_io import SemanticGateOutput

_COMPANY_SUBJECT_MARKERS: tuple[str, ...] = (
    "华润三九",
    "000999",
    "三九医药",
    "999.com.cn",
    "cr sanjiu",
)


def _evidence_mentions_company(ev: StoredEvidence) -> bool:
    hay = " ".join(
        [ev.title or "", ev.quoted_text or "", ev.publisher or "", ev.url or ""]
    ).lower()
    return any(marker in hay for marker in _COMPANY_SUBJECT_MARKERS)


def _url_in_domains(url: str, domains: tuple[str, ...]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d.lower() or host.endswith("." + d.lower()) for d in domains)


async def run_evidence_gate_step(
    run: RunRecord,
    *,
    evidences: list[StoredEvidence],
    findings: list[StoredFinding],
    llm: LLMClient,
    persist_updates: Callable[[list[tuple[int, bool, str]]], Awaitable[None]] | None = None,
) -> tuple[StepExecutionOutput, list[tuple[int, bool, str]]]:
    cfg = run.config_snapshot
    retrieval_cfg = cfg.get("retrieval") or {}
    model = (cfg.get("llm") or {}).get("text_model", "deepseek-v4-pro")
    max_quote_chars = int(retrieval_cfg.get("max_quote_chars", 200))

    ev_by_id = {e.id: e for e in evidences}
    updates: dict[int, tuple[bool, str]] = {}
    semantic_candidates: list[dict] = []
    candidate_finding_ids: list[int] = []
    seen_statements: set[tuple[str, str]] = set()

    # Layer 1: Deterministic gate (quote bounds, URL, dedup, window / authoritative unknown-date)
    for f in findings:
        linked = [ev_by_id[eid] for eid in f.evidence_ids if eid in ev_by_id]
        if not linked:
            updates[f.id] = (False, "deterministic: missing linked evidence")
            continue

        norm_key = (f.perspective, " ".join(f.statement.lower().split()))
        if norm_key in seen_statements:
            updates[f.id] = (False, "deterministic: duplicate finding statement")
            continue
        seen_statements.add(norm_key)

        policy = build_channel_policy(f.perspective, retrieval_cfg)
        det_error: str | None = None
        for ev in linked:
            if not ev.url.startswith(("http://", "https://")):
                det_error = "deterministic: invalid evidence URL"
                break
            if not ev.quoted_text.strip() or len(ev.quoted_text) > max_quote_chars:
                det_error = f"deterministic: quote length out of bounds (<= {max_quote_chars})"
                break
            if ev.published_at is not None:
                if not (run.window_start <= ev.published_at <= run.window_end):
                    det_error = (
                        f"deterministic: evidence date {ev.published_at} outside window "
                        f"{run.window_start}..{run.window_end}"
                    )
                    break
            else:
                # Per SKELETON.md #9: allow date_unknown ONLY on authoritative domains
                if not _url_in_domains(ev.url, policy.authoritative_domains):
                    det_error = "deterministic: unknown date on non-authoritative domain"
                    break

        if det_error:
            updates[f.id] = (False, det_error)
            continue

        # Hard subject guard: COMPANY ("我情") MUST cite evidence mentioning CR Sanjiu directly
        if f.perspective == StepName.COMPANY.value and not any(
            _evidence_mentions_company(ev) for ev in linked
        ):
            updates[f.id] = (
                False,
                "deterministic: COMPANY finding must directly cite CR Sanjiu (华润三九/000999)",
            )
            continue

        cand_idx = len(semantic_candidates)
        candidate_finding_ids.append(f.id)
        semantic_candidates.append(
            {
                "finding_index": cand_idx,
                "perspective": f.perspective,
                "statement": f.statement,
                "analysis": f.analysis,
                "evidences": [
                    {
                        "url": ev.url,
                        "published_at": ev.published_at.isoformat() if ev.published_at else None,
                        "date_unknown": ev.date_unknown,
                        "quoted_text": ev.quoted_text,
                    }
                    for ev in linked
                ],
            }
        )

    # Layer 2: Independent semantic reviewer
    usages = []
    if semantic_candidates:
        msgs = build_semantic_gate_messages(
            window_start=run.window_start,
            window_end=run.window_end,
            candidates=semantic_candidates,
        )
        gate_out, usage = await llm.complete_json(model, msgs, SemanticGateOutput)
        usages.append(usage)
        verdict_map = {v.finding_index: v for v in gate_out.verdicts}
        for idx, fid in enumerate(candidate_finding_ids):
            verdict = verdict_map.get(idx)
            if verdict is None:
                updates[fid] = (False, "semantic: reviewer omitted verdict")
            else:
                updates[fid] = (verdict.passed, f"semantic: {verdict.reason}")

    update_list = [(fid, passed, reason) for fid, (passed, reason) in updates.items()]
    if persist_updates is not None:
        await persist_updates(update_list)

    # Confirmed policy: allow 1..4 perspectives with zero passing findings as
    # "no major public changes this month" (recorded in output_json), as long as
    # the run retains >= 1 passing finding overall. Only fail GATE_ALL_REJECTED if all 5 are empty.
    passed_by_perspective: dict[str, int] = {s.value: 0 for s in PERSPECTIVE_STEPS}
    for f in findings:
        passed, _ = updates.get(f.id, (False, ""))
        if passed and f.perspective in passed_by_perspective:
            passed_by_perspective[f.perspective] += 1

    total_passed = sum(passed_by_perspective.values())
    no_major_changes = [p for p, count in passed_by_perspective.items() if count == 0]
    if total_passed == 0:
        raise StepExecutionError(
            ErrorCategory.GATE_ALL_REJECTED.value,
            "Evidence gate left zero passing findings across all 5 perspectives.",
        )

    output = StepExecutionOutput(
        output_json={
            "total_findings": len(findings),
            "passed_findings": total_passed,
            "rejected_findings": sum(1 for _, p, _ in update_list if not p),
            "passed_by_perspective": passed_by_perspective,
            "no_major_changes_perspectives": no_major_changes,
        },
        tokens_json=sum_usages(usages),
    )
    return output, update_list
