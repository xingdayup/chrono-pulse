"""SYNTHESIS step: compiles passed findings into Markdown with deterministic reference appendix."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import StepExecutionError
from app.db.enums import PERSPECTIVE_STEPS, ErrorCategory
from app.engine.store import RunRecord, StoredEvidence, StoredFinding
from app.llm.deepseek import LLMClient
from app.llm.prompts import build_synthesis_messages
from app.llm.usage import sum_usages
from app.retrieval.guards import canonicalize_url
from app.schemas.llm_io import SynthesisOutput


@dataclass(slots=True)
class SynthesisStepOutput:
    title: str
    summary: str
    draft_markdown: str
    output_json: dict
    tokens_json: dict


async def run_synthesis_step(
    run: RunRecord,
    *,
    evidences: list[StoredEvidence],
    findings: list[StoredFinding],
    llm: LLMClient,
    wiki_memory: dict | None = None,
) -> SynthesisStepOutput:
    model = (run.config_snapshot.get("llm") or {}).get("text_model", "deepseek-v4-pro")
    ev_by_id = {e.id: e for e in evidences}

    passed = [f for f in findings if f.gate_passed]
    if not passed:
        raise StepExecutionError(
            ErrorCategory.GATE_ALL_REJECTED.value,
            "No gate-passed findings available for synthesis.",
        )

    # Deduplicate referenced URLs via canonicalization and assign sequential numbers [1..N]
    ref_num_by_url: dict[str, int] = {}
    numbered_refs: list[dict] = []

    def _register_ref(ev: StoredEvidence) -> int:
        canon_url = canonicalize_url(ev.url)
        if canon_url not in ref_num_by_url:
            num = len(numbered_refs) + 1
            ref_num_by_url[canon_url] = num
            numbered_refs.append(
                {
                    "ref": num,
                    "title": ev.title,
                    "url": canon_url,
                    "publisher": ev.publisher or "",
                    "published_at": ev.published_at.isoformat() if ev.published_at else "日期未知",
                }
            )
        return ref_num_by_url[canon_url]

    findings_by_perspective: dict[str, list[dict]] = {s.value: [] for s in PERSPECTIVE_STEPS}
    for f in passed:
        linked_evs = [ev_by_id[eid] for eid in f.evidence_ids if eid in ev_by_id]
        refs = [_register_ref(ev) for ev in linked_evs]
        dates = sorted({ev.published_at.isoformat() for ev in linked_evs if ev.published_at})
        pubs = list(dict.fromkeys(ev.publisher for ev in linked_evs if ev.publisher))
        findings_by_perspective.setdefault(f.perspective, []).append(
            {
                "statement": f.statement,
                "analysis": f.analysis,
                "impact_level": f.impact_level,
                "confidence": f.confidence,
                "source_date": dates[0] if dates else "日期未知",
                "source_publisher": " / ".join(pubs[:2]) if pubs else "公开信源",
                "refs": sorted(set(refs)),
            }
        )

    no_major_changes = [
        s.value for s in PERSPECTIVE_STEPS if not findings_by_perspective.get(s.value)
    ]

    msgs = build_synthesis_messages(
        topic=run.topic,
        window_start=run.window_start,
        window_end=run.window_end,
        findings_by_perspective=findings_by_perspective,
        no_major_changes_perspectives=no_major_changes,
        numbered_refs=numbered_refs,
        run_type=run.run_type,
        wiki_memory=wiki_memory,
    )
    out, usage = await llm.complete_json(model, msgs, SynthesisOutput)

    # Programmatically prepend title/meta banner and append verified sources
    clean_title = out.title.strip()
    body = out.body_markdown.strip()
    header = (
        f"# {clean_title}\n\n"
        f"> **研究周期**：{run.window_start} 至 {run.window_end} ｜ "
        f"**观察视角**：华润三九（公开信源） ｜ "
        f"**过审结论**：{len(passed)} 条 ｜ **溯源信源**：{len(numbered_refs)} 篇\n\n"
    )
    if body.startswith("# "):
        body = body.split("\n", 1)[1].lstrip()

    ref_lines = ["\n\n## 可追溯参考来源\n"]
    for ref in numbered_refs:
        pub = (
            f"（{ref['publisher']}，{ref['published_at']}）"
            if ref["publisher"]
            else f"（{ref['published_at']}）"
        )
        ref_lines.append(f"- [{ref['ref']}] [{ref['title']}]({ref['url']}){pub}")
    draft_markdown = header + body + "\n" + "\n".join(ref_lines) + "\n"

    return SynthesisStepOutput(
        title=out.title.strip(),
        summary=out.summary.strip(),
        draft_markdown=draft_markdown,
        output_json={
            "title": out.title.strip(),
            "references_count": len(numbered_refs),
            "passed_findings_used": len(passed),
            "no_major_changes_perspectives": no_major_changes,
        },
        tokens_json=sum_usages([usage]),
    )
