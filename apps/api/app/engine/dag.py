"""Step DAG topology, downstream invalidation, and deterministic input/output hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.db.enums import PERSPECTIVE_STEPS, StepName

STEP_DEPS: dict[StepName, tuple[StepName, ...]] = {
    StepName.PLAN: (),
    StepName.POLITICS: (StepName.PLAN,),
    StepName.MARKET: (StepName.PLAN,),
    StepName.COMPETITOR: (StepName.PLAN,),
    StepName.CUSTOMER: (StepName.PLAN,),
    StepName.COMPANY: (StepName.PLAN,),
    StepName.EVIDENCE_GATE: PERSPECTIVE_STEPS,
    StepName.SYNTHESIS: (StepName.EVIDENCE_GATE,),
}

ALL_STEPS: tuple[StepName, ...] = (
    StepName.PLAN,
    *PERSPECTIVE_STEPS,
    StepName.EVIDENCE_GATE,
    StepName.SYNTHESIS,
)


def downstream_of(step: StepName) -> list[StepName]:
    """Return all transitive downstream steps that must be invalidated if `step` re-runs."""
    result: set[StepName] = set()
    frontier = {step}
    while frontier:
        next_frontier: set[StepName] = set()
        for candidate, deps in STEP_DEPS.items():
            if candidate not in result and any(d in frontier for d in deps):
                result.add(candidate)
                next_frontier.add(candidate)
        frontier = next_frontier
    return [s for s in ALL_STEPS if s in result]


def stable_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_input_hash(
    step: StepName,
    *,
    run_meta: dict[str, Any],
    config_snapshot: dict[str, Any],
    upstream_output_hashes: dict[str, str],
) -> str:
    payload = {
        "step": step.value,
        "run_meta": run_meta,
        "config": config_snapshot,
        "upstream": {
            dep.value: upstream_output_hashes.get(dep.value, "") for dep in STEP_DEPS[step]
        },
    }
    return stable_hash(payload)
