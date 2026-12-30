"""Durable checkpointed pipeline runner with failure attribution and resume support."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.core.errors import StepExecutionError
from app.db.enums import PERSPECTIVE_STEPS, ErrorCategory, StepName, StepStatus
from app.engine.dag import compute_input_hash, downstream_of, stable_hash
from app.engine.steps.evidence_gate import run_evidence_gate_step
from app.engine.steps.perspective import FetcherFn, run_perspective_step
from app.engine.steps.plan import run_plan_step
from app.engine.steps.synthesis import run_synthesis_step
from app.engine.store import RunRecord, RunRepository, StepRecord
from app.llm.deepseek import LLMClient
from app.retrieval.cninfo import DisclosureClient
from app.retrieval.search_tavily import Searcher
from app.storage.artifact_store import ArtifactStore
from app.wiki.service import WikiService

T = TypeVar("T")

_TRANSIENT_CATEGORIES = frozenset(
    {
        ErrorCategory.UPSTREAM_RATE_LIMIT.value,
        ErrorCategory.UPSTREAM_TIMEOUT.value,
    }
)


class Runner:
    """Executes and resumes five-perspective runs with per-step PostgreSQL checkpoints."""

    def __init__(
        self,
        *,
        repo: RunRepository,
        searcher: Searcher,
        llm: LLMClient,
        disclosure_client: DisclosureClient | None = None,
        wiki_service: WikiService | None = None,
        artifact_store: ArtifactStore | None = None,
        fetcher: FetcherFn | None = None,
        on_run_ready: Callable[[int, int], Awaitable[None]] | None = None,
        on_run_failed: Callable[[int], Awaitable[None]] | None = None,
        max_transient_retries: int = 2,
        retry_base_delay_s: float = 0.5,
        concurrency_limit: int = 1,
    ) -> None:
        self._repo = repo
        self._searcher = searcher
        self._llm = llm
        self._disclosure_client = disclosure_client
        self._wiki_service = wiki_service
        self._artifact_store = artifact_store
        self._fetcher = fetcher
        self._on_run_ready = on_run_ready
        self._on_run_failed = on_run_failed
        self._max_transient_retries = max_transient_retries
        self._retry_base_delay_s = retry_base_delay_s
        self._semaphore = asyncio.Semaphore(concurrency_limit)

    async def start(self, run_id: int) -> bool:
        return await self._execute(run_id)

    async def resume(self, run_id: int) -> bool:
        return await self._execute(run_id)

    def _run_meta(self, run: RunRecord) -> dict:
        return {
            "topic": run.topic,
            "question": run.question,
            "window_start": run.window_start.isoformat(),
            "window_end": run.window_end.isoformat(),
        }

    async def _run_with_transient_retries(self, fn: Callable[[], Awaitable[T]]) -> T:
        last_exc: StepExecutionError | None = None
        for attempt in range(self._max_transient_retries + 1):
            try:
                return await fn()
            except StepExecutionError as exc:
                last_exc = exc
                if (
                    exc.category not in _TRANSIENT_CATEGORIES
                    or attempt == self._max_transient_retries
                ):
                    raise
                await asyncio.sleep(self._retry_base_delay_s * (2**attempt))
        assert last_exc is not None
        raise last_exc

    def _should_skip(self, existing: StepRecord, input_hash: str) -> bool:
        return (
            existing.status == StepStatus.SUCCESS.value
            and existing.input_hash == input_hash
            and existing.output_hash is not None
        )

    async def _execute_step_guarded(
        self,
        run_id: int,
        step_name: StepName,
        input_hash: str,
        fn: Callable[[], Awaitable[tuple[dict, dict, list | None, list | None]]],
    ) -> bool:
        await self._repo.reset_steps(run_id, downstream_of(step_name))
        await self._repo.mark_step_running(run_id, step_name, input_hash)
        t0 = time.perf_counter()
        try:
            output_json, tokens_json, evidences, findings = await self._run_with_transient_retries(
                fn
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            await self._repo.save_step_success(
                run_id,
                step_name,
                output_json=output_json,
                output_hash=stable_hash(output_json),
                latency_ms=latency_ms,
                tokens_json=tokens_json,
                evidences=evidences,
                findings=findings,
            )
            return True
        except StepExecutionError as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            await self._repo.save_step_failure(
                run_id,
                step_name,
                error_category=exc.category,
                error_summary=exc.summary,
                latency_ms=latency_ms,
            )
            return False
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            await self._repo.save_step_failure(
                run_id,
                step_name,
                error_category=ErrorCategory.INTERNAL.value,
                error_summary=f"Unexpected error in {step_name.value}: {exc}",
                latency_ms=latency_ms,
            )
            return False

    async def _fail_run(self, run_id: int) -> bool:
        await self._repo.mark_run_failed(run_id)
        if self._on_run_failed is not None:
            try:
                await self._on_run_failed(run_id)
            except Exception:
                pass
        return False

    async def _execute(self, run_id: int) -> bool:
        async with self._semaphore:
            run = await self._repo.get_run(run_id)
            await self._repo.mark_run_running(run_id)
            steps = await self._repo.ensure_steps(run_id)
            run_meta = self._run_meta(run)

            # Load longitudinal Wiki memory once per run (gracefully empty on first month)
            wiki_memory: dict | None = None
            if self._wiki_service is not None:
                try:
                    ctx = await self._wiki_service.load_memory_context()
                    if not ctx.is_empty():
                        wiki_memory = ctx.to_prompt_dict()
                except Exception:
                    wiki_memory = None

            # 1. PLAN
            plan_hash = compute_input_hash(
                StepName.PLAN,
                run_meta=run_meta,
                config_snapshot=run.config_snapshot,
                upstream_output_hashes={},
            )
            if not self._should_skip(steps[StepName.PLAN.value], plan_hash):

                async def _do_plan():
                    res = await run_plan_step(run, llm=self._llm, wiki_memory=wiki_memory)
                    return res.output_json, res.tokens_json, None, None

                ok = await self._execute_step_guarded(run_id, StepName.PLAN, plan_hash, _do_plan)
                if not ok:
                    return await self._fail_run(run_id)

            steps = await self._repo.get_steps(run_id)
            plan_step = steps[StepName.PLAN.value]
            assert plan_step.output_json is not None and plan_step.output_hash is not None

            # 2. Five perspectives in parallel (strictly all 5 must succeed per PRD)
            async def _run_one_perspective(step_name: StepName) -> bool:
                p_hash = compute_input_hash(
                    step_name,
                    run_meta=run_meta,
                    config_snapshot=run.config_snapshot,
                    upstream_output_hashes={StepName.PLAN.value: plan_step.output_hash or ""},
                )
                if self._should_skip(steps[step_name.value], p_hash):
                    return True

                async def _do_persp():
                    res = await run_perspective_step(
                        run,
                        step_name,
                        plan_output=plan_step.output_json or {},
                        searcher=self._searcher,
                        llm=self._llm,
                        disclosure_client=self._disclosure_client,
                        artifact_store=self._artifact_store,
                        fetcher=self._fetcher,
                    )
                    return res.output_json, res.tokens_json, res.evidences, res.findings

                return await self._execute_step_guarded(run_id, step_name, p_hash, _do_persp)

            persp_results = await asyncio.gather(
                *(_run_one_perspective(s) for s in PERSPECTIVE_STEPS)
            )
            if not all(persp_results):
                return await self._fail_run(run_id)

            steps = await self._repo.get_steps(run_id)
            persp_hashes = {s.value: (steps[s.value].output_hash or "") for s in PERSPECTIVE_STEPS}

            # 3. EVIDENCE_GATE
            gate_hash = compute_input_hash(
                StepName.EVIDENCE_GATE,
                run_meta=run_meta,
                config_snapshot=run.config_snapshot,
                upstream_output_hashes=persp_hashes,
            )
            if not self._should_skip(steps[StepName.EVIDENCE_GATE.value], gate_hash):

                async def _do_gate():
                    evidences, findings = await self._repo.get_evidences_and_findings(run_id)
                    res, _ = await run_evidence_gate_step(
                        run,
                        evidences=evidences,
                        findings=findings,
                        llm=self._llm,
                        persist_updates=lambda u: self._repo.update_gate_results(run_id, u),
                    )
                    return res.output_json, res.tokens_json, None, None

                ok = await self._execute_step_guarded(
                    run_id, StepName.EVIDENCE_GATE, gate_hash, _do_gate
                )
                if not ok:
                    return await self._fail_run(run_id)

            steps = await self._repo.get_steps(run_id)
            gate_step = steps[StepName.EVIDENCE_GATE.value]

            # 4. SYNTHESIS
            syn_hash = compute_input_hash(
                StepName.SYNTHESIS,
                run_meta=run_meta,
                config_snapshot=run.config_snapshot,
                upstream_output_hashes={StepName.EVIDENCE_GATE.value: gate_step.output_hash or ""},
            )
            draft_result: dict[str, str] = {}
            if not self._should_skip(steps[StepName.SYNTHESIS.value], syn_hash):

                async def _do_syn():
                    evidences, findings = await self._repo.get_evidences_and_findings(run_id)
                    res = await run_synthesis_step(
                        run,
                        evidences=evidences,
                        findings=findings,
                        llm=self._llm,
                        wiki_memory=wiki_memory,
                    )
                    draft_result["title"] = res.title
                    draft_result["summary"] = res.summary
                    draft_result["draft_markdown"] = res.draft_markdown
                    return res.output_json, res.tokens_json, None, None

                ok = await self._execute_step_guarded(run_id, StepName.SYNTHESIS, syn_hash, _do_syn)
                if not ok:
                    return await self._fail_run(run_id)

            if draft_result:
                report_id = await self._repo.mark_run_ready(
                    run_id,
                    title=draft_result["title"],
                    summary=draft_result["summary"],
                    draft_markdown=draft_result["draft_markdown"],
                )
                if self._on_run_ready is not None:
                    try:
                        await self._on_run_ready(run_id, report_id)
                    except Exception:
                        pass
            return True
