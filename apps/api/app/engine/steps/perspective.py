"""Perspective step: dual-channel search, fetch, parse, citation backfill + 1x self-repair."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory, StepName
from app.engine.store import EvidenceDraft, FindingDraft, RunRecord
from app.llm.deepseek import LLMClient
from app.llm.prompts import build_citation_repair_messages, build_perspective_messages
from app.llm.usage import Usage, sum_usages
from app.retrieval.guards import canonicalize_url, looks_like_spam_hit
from app.retrieval.html_parser import parse_html
from app.retrieval.models import ParsedDoc
from app.retrieval.pdf_parser import parse_pdf
from app.retrieval.policy import build_channel_policy, select_with_authoritative_quota
from app.retrieval.safe_fetcher import FetchedDoc, FetchError, FetchPolicy, safe_fetch
from app.retrieval.search_tavily import Searcher, SearchHit, SearchQuery
from app.schemas.llm_io import PerspectiveDraftOutput
from app.storage.artifact_store import ArtifactStore

FetcherFn = Callable[[str], Awaitable[FetchedDoc]]


@dataclass(slots=True)
class PerspectiveStepOutput:
    output_json: dict
    tokens_json: dict
    evidences: list[EvidenceDraft]
    findings: list[FindingDraft]


def _build_numbered_sources(docs: list[ParsedDoc]) -> list[dict]:
    numbered: list[dict] = []
    for src_idx, doc in enumerate(docs):
        numbered.append(
            {
                "source_index": src_idx,
                "url": doc.url,
                "title": doc.title,
                "publisher": doc.publisher,
                "published_at": doc.published_at.isoformat() if doc.published_at else None,
                "date_unknown": doc.date_unknown,
                "excerpts": [
                    {
                        "excerpt_index": ex.excerpt_index,
                        "location": ex.source_location,
                        "text": ex.text,
                    }
                    for ex in doc.excerpts
                ],
            }
        )
    return numbered


def _validate_and_backfill(
    perspective: str,
    draft: PerspectiveDraftOutput,
    docs: list[ParsedDoc],
    *,
    max_quote_chars: int,
) -> tuple[list[EvidenceDraft], list[FindingDraft], list[str]]:
    """Verify citation indices deterministically and backfill verbatim text from parsed excerpts."""
    errors: list[str] = []
    evidences: list[EvidenceDraft] = []
    ev_index_by_pair: dict[tuple[int, int], int] = {}
    findings: list[FindingDraft] = []

    excerpt_maps = [{ex.excerpt_index: ex for ex in doc.excerpts} for doc in docs]

    for f_idx, item in enumerate(draft.findings):
        local_indices: list[int] = []
        for cit in item.citations:
            if cit.source_index < 0 or cit.source_index >= len(docs):
                errors.append(
                    f"finding[{f_idx}] source_index {cit.source_index} "
                    f"out of range [0, {len(docs) - 1}]"
                )
                continue
            ex_map = excerpt_maps[cit.source_index]
            if cit.excerpt_index not in ex_map:
                errors.append(
                    f"finding[{f_idx}] excerpt_index {cit.excerpt_index} "
                    f"missing in source {cit.source_index}"
                )
                continue

            doc = docs[cit.source_index]
            ex = ex_map[cit.excerpt_index]
            if len(ex.text) > max_quote_chars:
                errors.append(
                    f"finding[{f_idx}] excerpt ({cit.source_index},{cit.excerpt_index}) "
                    f"exceeds {max_quote_chars} chars"
                )
                continue

            pair = (cit.source_index, cit.excerpt_index)
            if pair not in ev_index_by_pair:
                ev_index_by_pair[pair] = len(evidences)
                evidences.append(
                    EvidenceDraft(
                        perspective=perspective,
                        step_name=perspective,
                        source_type=ex.source_type.value,
                        url=doc.url,
                        publisher=doc.publisher,
                        title=doc.title,
                        published_at=doc.published_at,
                        date_unknown=doc.date_unknown,
                        source_location=ex.source_location,
                        quoted_text=ex.text,  # verbatim backfill — LLM never writes quotes
                        snapshot_sha=doc.snapshot_sha,
                        figure_sha=None,
                    )
                )
            ev_local = ev_index_by_pair[pair]
            if ev_local not in local_indices:
                local_indices.append(ev_local)

        if not local_indices:
            errors.append(f"finding[{f_idx}] has no valid citations")
            continue

        findings.append(
            FindingDraft(
                perspective=perspective,
                step_name=perspective,
                statement=item.statement.strip(),
                analysis=item.analysis.strip(),
                impact_level=item.impact_level.value,
                confidence=item.confidence,
                local_evidence_indices=local_indices,
            )
        )

    return evidences, findings, errors


async def run_perspective_step(
    run: RunRecord,
    step_name: StepName,
    *,
    plan_output: dict,
    searcher: Searcher,
    llm: LLMClient,
    artifact_store: ArtifactStore | None = None,
    fetcher: FetcherFn | None = None,
) -> PerspectiveStepOutput:
    perspective = step_name.value
    cfg = run.config_snapshot
    retrieval_cfg = cfg.get("retrieval") or {}
    model = (cfg.get("llm") or {}).get("text_model", "deepseek-v4-pro")
    max_quote_chars = int(retrieval_cfg.get("max_quote_chars", 200))

    policy = build_channel_policy(perspective, retrieval_cfg)

    persp_plan = next(
        (p for p in plan_output.get("perspectives", []) if p.get("perspective") == perspective),
        None,
    )
    if not persp_plan:
        raise StepExecutionError(
            ErrorCategory.INTERNAL.value,
            f"Missing plan entry for perspective {perspective}.",
        )

    queries: list[str] = persp_plan["search_queries"]
    focus_questions: list[str] = persp_plan["focus_questions"]

    # 1. Dual-channel search (AUTHORITATIVE + OPEN) with authoritative quota preservation
    auth_hits: list[SearchHit] = []
    open_hits: list[SearchHit] = []
    for query in queries[:3]:
        if policy.authoritative_domains:
            auth_q = SearchQuery(
                query=query,
                include_domains=policy.authoritative_domains,
                exclude_domains=policy.exclude_domains,
                max_results=policy.max_results_per_query,
                start_date=run.window_start,
                end_date=run.window_end,
            )
            auth_hits.extend(await searcher.search(auth_q, channel="AUTHORITATIVE"))

        open_q = SearchQuery(
            query=query,
            exclude_domains=policy.exclude_domains,
            max_results=policy.max_results_per_query,
            start_date=run.window_start,
            end_date=run.window_end,
        )
        open_hits.extend(await searcher.search(open_q, channel="OPEN"))

    auth_hits = [h for h in auth_hits if not looks_like_spam_hit(h.url, h.title)]
    open_hits = [h for h in open_hits if not looks_like_spam_hit(h.url, h.title)]

    merged_hits = select_with_authoritative_quota(
        auth_hits,
        open_hits,
        key_fn=lambda h: canonicalize_url(h.url),
        max_total=policy.max_results_per_query,
        authoritative_quota=policy.authoritative_quota,
    )
    if not merged_hits:
        raise StepExecutionError(
            ErrorCategory.SEARCH_EMPTY.value,
            f"No search results returned for perspective {perspective}.",
        )

    # 2. Safe fetch + parse (CPU PDF parsing offloaded to worker thread)
    async def _default_fetch(url: str) -> FetchedDoc:
        return await safe_fetch(url, policy=FetchPolicy(), artifact_store=artifact_store)

    fetch_fn = fetcher or _default_fetch
    parsed_docs: list[ParsedDoc] = []
    fetch_errors: list[str] = []

    for hit in merged_hits:
        try:
            fetched = await fetch_fn(hit.url)
            if fetched.is_pdf:
                parsed = await asyncio.to_thread(parse_pdf, fetched, fallback_title=hit.title)
            else:
                parsed = parse_html(fetched, fallback_title=hit.title)
            parsed_docs.append(parsed)
        except (FetchError, StepExecutionError) as exc:
            fetch_errors.append(f"{hit.url}: {exc}")

    if not parsed_docs:
        raise StepExecutionError(
            ErrorCategory.FETCH_FAILED.value,
            f"All {len(merged_hits)} URLs failed fetch/parse for {perspective}: "
            + "; ".join(fetch_errors[:3]),
        )

    # 3. Extract findings with numbered citation indices + max 1 local self-repair
    numbered_sources = _build_numbered_sources(parsed_docs)
    usages: list[Usage] = []

    messages = build_perspective_messages(
        perspective=perspective,
        topic=run.topic,
        window_start=run.window_start,
        window_end=run.window_end,
        focus_questions=focus_questions,
        numbered_sources=numbered_sources,
    )
    draft, u1 = await llm.complete_json(model, messages, PerspectiveDraftOutput)
    usages.append(u1)

    evidences, findings, cit_errors = _validate_and_backfill(
        perspective, draft, parsed_docs, max_quote_chars=max_quote_chars
    )

    repaired = False
    if cit_errors:
        repaired = True
        repair_msgs = build_citation_repair_messages(
            perspective=perspective,
            previous_draft=draft.model_dump(mode="json"),
            error_reason="; ".join(cit_errors),
            numbered_sources=numbered_sources,
        )
        draft2, u2 = await llm.complete_json(model, repair_msgs, PerspectiveDraftOutput)
        usages.append(u2)
        evidences, findings, cit_errors = _validate_and_backfill(
            perspective, draft2, parsed_docs, max_quote_chars=max_quote_chars
        )

    if cit_errors or not findings:
        raise StepExecutionError(
            ErrorCategory.CITATION_INVALID.value,
            f"Citation validation failed for {perspective} after repair: " + "; ".join(cit_errors),
        )

    return PerspectiveStepOutput(
        output_json={
            "perspective": perspective,
            "sources_parsed": len(parsed_docs),
            "sources_skipped": len(fetch_errors),
            "evidences_count": len(evidences),
            "findings_count": len(findings),
            "repaired": repaired,
        },
        tokens_json=sum_usages(usages),
        evidences=evidences,
        findings=findings,
    )
