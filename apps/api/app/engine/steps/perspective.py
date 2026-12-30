"""Perspective step: CNINFO + dual-channel search, 1-round gap reflection, citation backfill."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory, RunType, StepName
from app.engine.store import EvidenceDraft, FindingDraft, RunRecord
from app.llm.deepseek import LLMClient
from app.llm.prompts import (
    build_citation_repair_messages,
    build_gap_reflection_messages,
    build_perspective_messages,
)
from app.llm.usage import Usage, sum_usages
from app.retrieval.cninfo import (
    DEFAULT_COMPANY_TICKERS,
    DEFAULT_COMPETITOR_TICKERS,
    DisclosureClient,
    TickerSpec,
)
from app.retrieval.guards import canonicalize_url, looks_like_spam_hit
from app.retrieval.html_parser import parse_html
from app.retrieval.models import ParsedDoc
from app.retrieval.pdf_parser import parse_pdf
from app.retrieval.policy import build_channel_policy, select_with_authoritative_quota
from app.retrieval.safe_fetcher import FetchedDoc, FetchError, FetchPolicy, safe_fetch
from app.retrieval.search_tavily import Searcher, SearchHit, SearchQuery
from app.schemas.llm_io import GapReflectionOutput, PerspectiveDraftOutput
from app.storage.artifact_store import ArtifactStore

FetcherFn = Callable[[str], Awaitable[FetchedDoc]]


@dataclass(slots=True)
class PerspectiveStepOutput:
    output_json: dict
    tokens_json: dict
    evidences: list[EvidenceDraft]
    findings: list[FindingDraft]


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _tickers_for_perspective(perspective: str, retrieval_cfg: dict) -> list[TickerSpec]:
    if perspective == StepName.COMPANY.value:
        raw = retrieval_cfg.get("company_tickers")
        defaults = DEFAULT_COMPANY_TICKERS
    elif perspective == StepName.COMPETITOR.value:
        raw = retrieval_cfg.get("competitor_tickers")
        defaults = DEFAULT_COMPETITOR_TICKERS
    else:
        return []

    if raw is None:
        return list(defaults)
    specs: list[TickerSpec] = []
    for item in raw:
        if isinstance(item, dict) and item.get("code"):
            specs.append(
                TickerSpec(
                    code=str(item["code"]).strip(),
                    name=str(item.get("name") or item["code"]).strip(),
                    column=str(item.get("column") or "szse").strip(),
                )
            )
    return specs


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


def _build_round1_summaries(docs: list[ParsedDoc]) -> list[dict]:
    return [
        {
            "title": d.title,
            "publisher": d.publisher,
            "published_at": d.published_at.isoformat() if d.published_at else None,
            "source_type": d.source_type.value,
            "sample_excerpts": [ex.text for ex in d.excerpts[:3]],
        }
        for d in docs
    ]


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


async def _fetch_and_parse_hits(
    hits: list[SearchHit],
    *,
    fetch_fn: FetcherFn,
    seen_canon_urls: set[str],
) -> tuple[list[ParsedDoc], list[str], int]:
    parsed_docs: list[ParsedDoc] = []
    fetch_errors: list[str] = []
    cninfo_parsed = 0

    for hit in hits:
        canon = canonicalize_url(hit.url)
        if canon in seen_canon_urls:
            continue
        seen_canon_urls.add(canon)
        try:
            fetched = await fetch_fn(hit.url)
            hint_date = _parse_iso_date(hit.published_date)
            if fetched.is_pdf:
                parsed = await asyncio.to_thread(
                    parse_pdf,
                    fetched,
                    fallback_title=hit.title,
                    fallback_date=hint_date if hit.channel == "CNINFO" else None,
                    fallback_publisher=hit.publisher_hint,
                )
            else:
                parsed = parse_html(fetched, fallback_title=hit.title)
            parsed_docs.append(parsed)
            if hit.channel == "CNINFO":
                cninfo_parsed += 1
        except (FetchError, StepExecutionError) as exc:
            fetch_errors.append(f"{hit.url}: {exc}")

    return parsed_docs, fetch_errors, cninfo_parsed


async def run_perspective_step(
    run: RunRecord,
    step_name: StepName,
    *,
    plan_output: dict,
    searcher: Searcher,
    llm: LLMClient,
    disclosure_client: DisclosureClient | None = None,
    artifact_store: ArtifactStore | None = None,
    fetcher: FetcherFn | None = None,
) -> PerspectiveStepOutput:
    perspective = step_name.value
    cfg = run.config_snapshot
    retrieval_cfg = cfg.get("retrieval") or {}
    llm_cfg = cfg.get("llm") or {}
    model = llm_cfg.get("text_model", "deepseek-v4-pro")
    fast_model = llm_cfg.get("fast_model") or llm_cfg.get("vision_model") or model
    max_quote_chars = int(retrieval_cfg.get("max_quote_chars", 200))
    max_reflection_rounds = int(retrieval_cfg.get("max_reflection_rounds", 1))
    cninfo_enabled = bool(retrieval_cfg.get("cninfo_enabled", True))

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

    # 1A. Optional direct CNINFO statutory disclosure channel (MONTHLY runs only)
    cninfo_hits: list[SearchHit] = []
    if cninfo_enabled and disclosure_client is not None and run.run_type != RunType.SPECIAL.value:
        tickers = _tickers_for_perspective(perspective, retrieval_cfg)
        if tickers:
            try:
                cninfo_hits = await disclosure_client.fetch_disclosures(
                    tickers,
                    start_date=run.window_start,
                    end_date=run.window_end,
                    max_per_ticker=2 if perspective == StepName.COMPETITOR.value else 3,
                )
            except Exception:
                # Graceful degradation: never break the perspective if CNINFO hiccups
                cninfo_hits = []

    # 1B. Round-1 dual-channel search (AUTHORITATIVE + OPEN) with authoritative quota preservation
    auth_hits: list[SearchHit] = list(cninfo_hits)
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

    # Ensure CNINFO disclosures don't crowd out regular authoritative quota
    effective_max = policy.max_results_per_query + min(len(cninfo_hits), 3)
    effective_quota = policy.authoritative_quota + min(len(cninfo_hits), 3)
    merged_hits = select_with_authoritative_quota(
        auth_hits,
        open_hits,
        key_fn=lambda h: canonicalize_url(h.url),
        max_total=effective_max,
        authoritative_quota=effective_quota,
    )
    if not merged_hits:
        raise StepExecutionError(
            ErrorCategory.SEARCH_EMPTY.value,
            f"No search results returned for perspective {perspective}.",
        )

    # 2. Round-1 safe fetch + parse (CPU PDF parsing offloaded to worker thread)
    async def _default_fetch(url: str) -> FetchedDoc:
        return await safe_fetch(url, policy=FetchPolicy(), artifact_store=artifact_store)

    fetch_fn = fetcher or _default_fetch
    seen_canon_urls: set[str] = set()
    parsed_docs, fetch_errors, cninfo_parsed = await _fetch_and_parse_hits(
        merged_hits,
        fetch_fn=fetch_fn,
        seen_canon_urls=seen_canon_urls,
    )

    # 3. Optional 1-round Gap Reflection & targeted follow-up search (node-DeepResearch pattern)
    usages: list[Usage] = []
    reflection_triggered = False
    missing_aspects: list[str] = []
    followup_queries: list[str] = []
    followup_docs_added = 0

    if max_reflection_rounds >= 1 and parsed_docs:
        refl_msgs = build_gap_reflection_messages(
            perspective=perspective,
            topic=run.topic,
            window_start=run.window_start,
            window_end=run.window_end,
            focus_questions=focus_questions,
            round1_summaries=_build_round1_summaries(parsed_docs),
        )
        try:
            reflection, u_refl = await llm.complete_json(fast_model, refl_msgs, GapReflectionOutput)
            usages.append(u_refl)
            if not reflection.sufficient and reflection.follow_up_queries:
                reflection_triggered = True
                missing_aspects = list(reflection.missing_aspects)
                followup_queries = list(reflection.follow_up_queries[:2])

                fu_auth: list[SearchHit] = []
                fu_open: list[SearchHit] = []
                for fq in followup_queries:
                    if policy.authoritative_domains:
                        fu_auth.extend(
                            await searcher.search(
                                SearchQuery(
                                    query=fq,
                                    include_domains=policy.authoritative_domains,
                                    exclude_domains=policy.exclude_domains,
                                    max_results=4,
                                    start_date=run.window_start,
                                    end_date=run.window_end,
                                ),
                                channel="AUTHORITATIVE",
                            )
                        )
                    fu_open.extend(
                        await searcher.search(
                            SearchQuery(
                                query=fq,
                                exclude_domains=policy.exclude_domains,
                                max_results=4,
                                start_date=run.window_start,
                                end_date=run.window_end,
                            ),
                            channel="OPEN",
                        )
                    )

                fu_auth = [
                    h
                    for h in fu_auth
                    if not looks_like_spam_hit(h.url, h.title)
                    and canonicalize_url(h.url) not in seen_canon_urls
                ]
                fu_open = [
                    h
                    for h in fu_open
                    if not looks_like_spam_hit(h.url, h.title)
                    and canonicalize_url(h.url) not in seen_canon_urls
                ]
                fu_merged = select_with_authoritative_quota(
                    fu_auth,
                    fu_open,
                    key_fn=lambda h: canonicalize_url(h.url),
                    max_total=4,
                    authoritative_quota=2,
                )
                extra_docs, extra_errs, _ = await _fetch_and_parse_hits(
                    fu_merged,
                    fetch_fn=fetch_fn,
                    seen_canon_urls=seen_canon_urls,
                )
                parsed_docs.extend(extra_docs)
                fetch_errors.extend(extra_errs)
                followup_docs_added = len(extra_docs)
        except StepExecutionError:
            # Reflection is a bounded enhancement; fall back to Round-1 docs on reflection error
            pass

    if not parsed_docs:
        raise StepExecutionError(
            ErrorCategory.FETCH_FAILED.value,
            f"All {len(merged_hits)} URLs failed fetch/parse for {perspective}: "
            + "; ".join(fetch_errors[:3]),
        )

    # 4. Extract findings with numbered citation indices + max 1 local self-repair
    numbered_sources = _build_numbered_sources(parsed_docs)
    messages = build_perspective_messages(
        perspective=perspective,
        topic=run.topic,
        window_start=run.window_start,
        window_end=run.window_end,
        focus_questions=focus_questions,
        numbered_sources=numbered_sources,
        run_type=run.run_type,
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
            "cninfo_hits": len(cninfo_hits),
            "cninfo_docs_parsed": cninfo_parsed,
            "reflection_triggered": reflection_triggered,
            "reflection_missing_aspects": missing_aspects,
            "followup_queries": followup_queries,
            "followup_docs_added": followup_docs_added,
            "evidences_count": len(evidences),
            "findings_count": len(findings),
            "repaired": repaired,
        },
        tokens_json=sum_usages(usages),
        evidences=evidences,
        findings=findings,
    )
