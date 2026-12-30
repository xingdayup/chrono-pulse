"""PLAN step: generates per-perspective focus questions and search queries."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import StepExecutionError
from app.db.enums import PERSPECTIVE_STEPS, ErrorCategory
from app.engine.store import RunRecord
from app.llm.deepseek import LLMClient
from app.llm.prompts import build_plan_messages
from app.llm.usage import sum_usages
from app.schemas.llm_io import PlanOutput


@dataclass(slots=True)
class StepExecutionOutput:
    output_json: dict
    tokens_json: dict


async def run_plan_step(
    run: RunRecord,
    *,
    llm: LLMClient,
    wiki_memory: dict | None = None,
) -> StepExecutionOutput:
    cfg = run.config_snapshot
    model = (cfg.get("llm") or {}).get("text_model", "deepseek-v4-pro")
    competitors = (cfg.get("retrieval") or {}).get("competitors") or []

    messages = build_plan_messages(
        topic=run.topic,
        question=run.question,
        window_start=run.window_start,
        window_end=run.window_end,
        competitors=competitors,
        run_type=run.run_type,
        wiki_memory=wiki_memory,
    )
    plan, usage = await llm.complete_json(model, messages, PlanOutput)

    seen = {p.perspective for p in plan.perspectives}
    required = {s.value for s in PERSPECTIVE_STEPS}
    if seen != required:
        raise StepExecutionError(
            ErrorCategory.LLM_INVALID_OUTPUT.value,
            f"Plan output perspectives mismatch: got {sorted(seen)}, expected {sorted(required)}.",
        )

    return StepExecutionOutput(
        output_json=plan.model_dump(mode="json"),
        tokens_json=sum_usages([usage]),
    )
