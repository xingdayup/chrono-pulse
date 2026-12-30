"""Offline unit tests for Step 3: DeepSeek client, citation repair, evidence gate, resume."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from app.core.errors import StepExecutionError
from app.db.enums import (
    PERSPECTIVE_STEPS,
    ErrorCategory,
    ReportStatus,
    RunStatus,
    StepName,
    StepStatus,
)
from app.engine.runner import Runner
from app.llm.deepseek import DeepSeekClient
from app.retrieval.search_tavily import SearchHit
from app.schemas.config import EffectiveConfig
from app.schemas.llm_io import PlanOutput
from tests.fakes import (
    FakeDisclosureClient,
    FakeLLMClient,
    FakeSearcher,
    InMemoryRunRepository,
    build_fake_html_fetcher,
)


def _create_sample_run(repo: InMemoryRunRepository):
    cfg = EffectiveConfig().model_dump(mode="json")
    run, _ = repo.create_run(
        run_type="MONTHLY",
        slug="monthly-2026-11",
        topic="2026年11月健康AI五情月报",
        question="2026年11月健康AI行业在政行竞客我五方面有哪些重要公开变化？",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        idempotency_key="monthly-2026-11",
        config_snapshot=cfg,
    )
    return run


@pytest.mark.asyncio
async def test_full_pipeline_happy_path_and_citation_self_repair() -> None:
    repo = InMemoryRunRepository()
    run = _create_sample_run(repo)
    searcher = FakeSearcher()
    # Force POLITICS to emit an out-of-range excerpt_index on attempt 1 -> must self-repair locally
    llm = FakeLLMClient(bad_citation_once_for={StepName.POLITICS.value})

    runner = Runner(
        repo=repo,
        searcher=searcher,
        llm=llm,
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    ok = await runner.start(run.id)
    assert ok is True

    updated_run = await repo.get_run(run.id)
    assert updated_run.status == RunStatus.READY_FOR_REVIEW.value

    steps = await repo.get_steps(run.id)
    assert steps[StepName.POLITICS.value].output_json["repaired"] is True
    assert all(st.status == StepStatus.SUCCESS.value for st in steps.values())

    # Verify verbatim quote backfill and deterministic reference appendix
    evidences, findings = await repo.get_evidences_and_findings(run.id)
    assert len(evidences) == 5
    assert len(findings) == 5
    assert all(f.gate_passed for f in findings)
    assert all(len(e.quoted_text) <= 200 for e in evidences)

    report = repo.reports[repo.report_by_run[run.id]]
    assert report.status == ReportStatus.READY_FOR_REVIEW.value
    assert "## 可追溯参考来源" in report.draft_markdown
    assert "https://www.nhsa.gov.cn/art/2026/11/10/policy.html" in report.draft_markdown
    assert repo.run_totals[run.id]["total_input_tokens"] > 0


@pytest.mark.asyncio
async def test_failure_attribution_and_checkpoint_resume_skips_succeeded_steps() -> None:
    repo = InMemoryRunRepository()
    run = _create_sample_run(repo)
    searcher = FakeSearcher(fail_keywords={"COMPETITOR"})
    llm = FakeLLMClient()

    runner = Runner(
        repo=repo,
        searcher=searcher,
        llm=llm,
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    ok1 = await runner.start(run.id)
    assert ok1 is False
    assert (await repo.get_run(run.id)).status == RunStatus.FAILED.value
    assert run.id not in repo.report_by_run  # incomplete report must NEVER be synthesized

    steps_after_fail = await repo.get_steps(run.id)
    comp_step = steps_after_fail[StepName.COMPETITOR.value]
    assert comp_step.status == StepStatus.FAILED.value
    assert comp_step.error_category == ErrorCategory.SEARCH_EMPTY.value
    assert comp_step.error_summary and "COMPETITOR" in comp_step.error_summary
    assert steps_after_fail[StepName.EVIDENCE_GATE.value].status == StepStatus.PENDING.value
    assert steps_after_fail[StepName.SYNTHESIS.value].status == StepStatus.PENDING.value

    # Fix COMPETITOR failure and resume -> PLAN & other 4 perspectives must NOT re-run
    searcher.fail_keywords.clear()
    ok2 = await runner.resume(run.id)
    assert ok2 is True
    assert (await repo.get_run(run.id)).status == RunStatus.READY_FOR_REVIEW.value

    steps_after_resume = await repo.get_steps(run.id)
    assert steps_after_resume[StepName.PLAN.value].attempt == 1
    for unchanged in (
        StepName.POLITICS,
        StepName.MARKET,
        StepName.CUSTOMER,
        StepName.COMPANY,
    ):
        assert steps_after_resume[unchanged.value].attempt == 1
    assert steps_after_resume[StepName.COMPETITOR.value].attempt == 2
    assert steps_after_resume[StepName.EVIDENCE_GATE.value].attempt == 1
    assert steps_after_resume[StepName.SYNTHESIS.value].attempt == 1


@pytest.mark.asyncio
async def test_single_quiet_perspective_passes_as_no_major_changes() -> None:
    repo = InMemoryRunRepository()
    run = _create_sample_run(repo)
    old_url = "https://vcbeat.top/news/old_market_article.html"
    searcher = FakeSearcher(url_overrides={"MARKET": (old_url, "旧行业报告")})
    llm = FakeLLMClient()

    # MARKET article is outside 2026-11 window -> rejected deterministically,
    # while the other 4 perspectives pass -> Run succeeds with MARKET marked no_major_changes.
    fetcher = build_fake_html_fetcher(date_overrides={old_url: "2025年01月05日"})
    runner = Runner(repo=repo, searcher=searcher, llm=llm, fetcher=fetcher, retry_base_delay_s=0.0)
    ok = await runner.start(run.id)
    assert ok is True
    assert (await repo.get_run(run.id)).status == RunStatus.READY_FOR_REVIEW.value

    steps = await repo.get_steps(run.id)
    gate_step = steps[StepName.EVIDENCE_GATE.value]
    assert gate_step.status == StepStatus.SUCCESS.value
    assert gate_step.output_json["no_major_changes_perspectives"] == [StepName.MARKET.value]

    _, findings = await repo.get_evidences_and_findings(run.id)
    market_finding = next(f for f in findings if f.perspective == StepName.MARKET.value)
    assert market_finding.gate_passed is False
    assert "outside window" in (market_finding.gate_reason or "")


@pytest.mark.asyncio
async def test_all_five_perspectives_rejected_fails_with_gate_all_rejected() -> None:
    repo = InMemoryRunRepository()
    run = _create_sample_run(repo)
    searcher = FakeSearcher()
    llm = FakeLLMClient(reject_perspectives_in_gate={s.value for s in PERSPECTIVE_STEPS})

    runner = Runner(
        repo=repo,
        searcher=searcher,
        llm=llm,
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    ok = await runner.start(run.id)
    assert ok is False

    steps = await repo.get_steps(run.id)
    gate_step = steps[StepName.EVIDENCE_GATE.value]
    assert gate_step.status == StepStatus.FAILED.value
    assert gate_step.error_category == ErrorCategory.GATE_ALL_REJECTED.value

    _, findings = await repo.get_evidences_and_findings(run.id)
    assert len(findings) == 5
    assert all(
        not f.gate_passed and "simulated rejection" in (f.gate_reason or "") for f in findings
    )


@pytest.mark.asyncio
async def test_deepseek_client_parses_fenced_json_and_maps_429() -> None:
    plan_json = PlanOutput(
        topic_summary="test",
        perspectives=[
            {"perspective": s.value, "focus_questions": ["q"], "search_queries": ["s"]}
            for s in PERSPECTIVE_STEPS
        ],
    ).model_dump_json()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") == "Bearer rate-limited":
            return httpx.Response(429, text="too many requests")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": f"```json\n{plan_json}\n```"}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = DeepSeekClient("sk-test", client=http)
        out, usage = await client.complete_json("deepseek-v4-pro", [], PlanOutput)
        assert out.topic_summary == "test"
        assert usage.input_tokens == 1000
        assert usage.output_tokens == 500
        assert usage.estimated_cost_usd > 0

        rl_client = DeepSeekClient("rate-limited", client=http)
        with pytest.raises(StepExecutionError) as exc_info:
            await rl_client.complete_json("deepseek-v4-pro", [], PlanOutput)
        assert exc_info.value.category == ErrorCategory.UPSTREAM_RATE_LIMIT.value


@pytest.mark.asyncio
async def test_cninfo_injection_and_one_round_gap_reflection_followup() -> None:
    repo = InMemoryRunRepository()
    run = _create_sample_run(repo)
    searcher = FakeSearcher()
    # Trigger 1-round gap reflection ONLY for POLITICS; verify other 4 stay at 0 followups
    llm = FakeLLMClient(trigger_reflection_for={StepName.POLITICS.value})
    cninfo_url = "https://static.cninfo.com.cn/finalpage/2026-11-26/1225691371.html"
    disclosure = FakeDisclosureClient(
        hits_by_code={
            "000999": [
                SearchHit(
                    url=cninfo_url,
                    title="华润三九：2026年11月投资者关系活动记录表",
                    snippet="华润三九公开调研纪要",
                    published_date="2026-11-26",
                    channel="CNINFO",
                    publisher_hint="巨潮资讯（华润三九）",
                )
            ]
        }
    )

    runner = Runner(
        repo=repo,
        searcher=searcher,
        llm=llm,
        disclosure_client=disclosure,
        fetcher=build_fake_html_fetcher(),
        retry_base_delay_s=0.0,
    )
    ok = await runner.start(run.id)
    assert ok is True

    steps = await repo.get_steps(run.id)
    pol_out = steps[StepName.POLITICS.value].output_json
    assert pol_out["reflection_triggered"] is True
    assert pol_out["followup_docs_added"] == 1
    assert pol_out["sources_parsed"] == 2  # Round-1 doc + 1 follow-up doc
    assert (
        llm.calls.count("GapReflectionOutput") == 5
    )  # strictly 1 reflection check per perspective

    comp_out = steps[StepName.COMPANY.value].output_json
    assert comp_out["cninfo_hits"] == 1
    assert comp_out["cninfo_docs_parsed"] == 1
    assert comp_out["reflection_triggered"] is False
    assert ["000999"] in disclosure.calls
