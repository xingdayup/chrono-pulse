"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileEdit,
  Play,
  RefreshCw,
  RotateCcw,
} from "lucide-react";

import { RUN_STATUS_META, WIKI_STATUS_META, formatDateTime, formatNumber } from "@/lib/format";
import type { RunDetail, RunSummary } from "@/lib/types";

function defaultPreviousMonth(): string {
  const now = new Date();
  const y = now.getMonth() === 0 ? now.getFullYear() - 1 : now.getFullYear();
  const m = now.getMonth() === 0 ? 12 : now.getMonth();
  return `${y}-${String(m).padStart(2, "0")}`;
}

export function RunsConsole({ initialRuns }: { initialRuns: RunSummary[] }) {
  const [runs, setRuns] = useState<RunSummary[]>(initialRuns);
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [monthInput, setMonthInput] = useState<string>(defaultPreviousMonth);
  const [expandedRunId, setExpandedRunId] = useState<number | null>(null);
  const [detailsById, setDetailsById] = useState<Record<number, RunDetail>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const visibleRuns = runs.filter((r) =>
    statusFilter === "ALL" ? true : r.status === statusFilter
  );

  async function refreshRuns() {
    setBusy("refresh");
    try {
      const resp = await fetch("/api/admin/runs", { cache: "no-store" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "刷新任务列表失败");
      setRuns(data);
      if (expandedRunId !== null) {
        await loadDetail(expandedRunId);
      }
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof Error ? err.message : "刷新失败" });
    } finally {
      setBusy(null);
    }
  }

  async function loadDetail(runId: number) {
    const resp = await fetch(`/api/admin/runs/${runId}`, { cache: "no-store" });
    if (resp.ok) {
      const detail: RunDetail = await resp.json();
      setDetailsById((prev) => ({ ...prev, [runId]: detail }));
    }
  }

  async function toggleExpand(runId: number) {
    if (expandedRunId === runId) {
      setExpandedRunId(null);
      return;
    }
    setExpandedRunId(runId);
    await loadDetail(runId);
  }

  async function handleTriggerMonthly(e: React.FormEvent) {
    e.preventDefault();
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(monthInput.trim())) {
      setNotice({ kind: "err", text: "月份格式必须为 YYYY-MM（例如 2026-12）" });
      return;
    }
    setBusy("trigger");
    setNotice(null);
    try {
      const resp = await fetch("/api/admin/runs/monthly", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ month: monthInput.trim(), wait: false }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setNotice({ kind: "err", text: data.detail || "触发月报失败" });
        return;
      }
      setNotice({
        kind: "ok",
        text: data.created
          ? `已启动 ${monthInput.trim()} 月报调研（Run #${data.run.id}），后台异步执行中，可稍后点击“刷新”查看各步骤进度。`
          : `幂等命中：${monthInput.trim()} 月报已存在（Run #${data.run.id}，当前状态 ${data.run.status}）。`,
      });
      await refreshRuns();
    } finally {
      setBusy(null);
    }
  }

  async function handleResume(runId: number) {
    setBusy(`resume-${runId}`);
    setNotice(null);
    try {
      const resp = await fetch(`/api/admin/runs/${runId}/resume`, { method: "POST" });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setNotice({ kind: "err", text: data.detail || "续跑请求失败" });
        return;
      }
      setNotice({
        kind: "ok",
        text: `Run #${runId} 已发起断点续跑（跳过已成功步骤，仅重跑失败步骤及下游）。`,
      });
      await refreshRuns();
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-5">
      {/* Header + Manual Monthly Trigger */}
      <div className="rounded-2xl border border-stone-200/90 bg-white p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-zinc-900">调研任务与断点续跑台</h1>
          <p className="text-xs text-zinc-500 mt-1">
            查看五情流水线步骤状态、Token/成本统计与结构化失败归因；支持手动补跑任意月份与失败任务一键续跑。
          </p>
        </div>

        <form onSubmit={handleTriggerMonthly} className="flex items-center gap-2 flex-wrap">
          <input
            type="text"
            value={monthInput}
            onChange={(e) => setMonthInput(e.target.value)}
            placeholder="YYYY-MM"
            className="w-32 px-3 py-2 text-xs font-mono rounded-xl border border-stone-300 bg-stone-50 focus:bg-white focus:outline-none focus:border-teal-700"
          />
          <button
            type="submit"
            disabled={busy !== null}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {busy === "trigger" ? "派发中..." : "手动触发月报"}
          </button>
          <button
            type="button"
            onClick={refreshRuns}
            disabled={busy !== null}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-stone-200 bg-white hover:bg-stone-50 text-xs font-medium text-zinc-700 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy === "refresh" ? "animate-spin" : ""}`} />
            刷新
          </button>
        </form>
      </div>

      {notice ? (
        <div
          className={`rounded-xl px-4 py-3 text-xs flex items-center gap-2 border ${
            notice.kind === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          {notice.kind === "ok" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertCircle className="w-4 h-4 shrink-0" />
          )}
          <span>{notice.text}</span>
        </div>
      ) : null}

      {/* Status Filter Pills */}
      <div className="flex items-center gap-1.5 flex-wrap">
        {["ALL", "RUNNING", "READY_FOR_REVIEW", "PUBLISHED", "FAILED", "REJECTED"].map((st) => (
          <button
            key={st}
            type="button"
            onClick={() => setStatusFilter(st)}
            className={`px-3 py-1.5 rounded-full text-xs font-medium border cursor-pointer ${
              statusFilter === st
                ? "bg-zinc-900 text-white border-zinc-900"
                : "bg-white text-zinc-600 border-stone-200 hover:bg-stone-50"
            }`}
          >
            {st === "ALL" ? "全部状态" : RUN_STATUS_META[st]?.label || st}
          </button>
        ))}
      </div>

      {/* Runs Table */}
      <div className="rounded-2xl border border-stone-200/90 bg-white overflow-hidden shadow-xs">
        {visibleRuns.length === 0 ? (
          <div className="p-12 text-center text-sm text-zinc-500">当前筛选条件下暂无调研任务</div>
        ) : (
          <div className="divide-y divide-stone-100">
            {visibleRuns.map((run) => {
              const stMeta = RUN_STATUS_META[run.status] || {
                label: run.status,
                className: "bg-stone-100 text-stone-700 border-stone-200",
              };
              const wikiMeta = run.wiki_sync_status
                ? WIKI_STATUS_META[run.wiki_sync_status]
                : null;
              const isExpanded = expandedRunId === run.id;
              const detail = detailsById[run.id];

              return (
                <div key={run.id} className="p-4 sm:p-5 space-y-3">
                  <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <button
                        type="button"
                        onClick={() => toggleExpand(run.id)}
                        className="mt-0.5 p-1 rounded-md hover:bg-stone-100 text-zinc-500 cursor-pointer shrink-0"
                        title="展开/收起步骤详情"
                      >
                        {isExpanded ? (
                          <ChevronDown className="w-4 h-4" />
                        ) : (
                          <ChevronRight className="w-4 h-4" />
                        )}
                      </button>

                      <div className="min-w-0 space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono text-xs text-zinc-400">#{run.id}</span>
                          <span
                            className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${stMeta.className}`}
                          >
                            {stMeta.label}
                          </span>
                          {wikiMeta && run.wiki_sync_status !== "NOT_APPLICABLE" ? (
                            <span
                              className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${wikiMeta.className}`}
                            >
                              {wikiMeta.label}
                            </span>
                          ) : null}
                          <span className="text-sm font-bold text-zinc-900 truncate">
                            {run.topic}
                          </span>
                        </div>

                        <div className="text-xs text-zinc-500 flex items-center gap-3 flex-wrap tabular-nums">
                          <span>窗口：{run.window_start} ~ {run.window_end}</span>
                          <span>
                            Tokens：{formatNumber(run.total_input_tokens)} in /{" "}
                            {formatNumber(run.total_output_tokens)} out
                          </span>
                          <span>估算费用：${Number(run.estimated_cost_usd || 0).toFixed(4)}</span>
                          {run.finished_at ? (
                            <span>完成于 {formatDateTime(run.finished_at)}</span>
                          ) : null}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0 pl-7 lg:pl-0">
                      {run.status === "FAILED" ? (
                        <button
                          type="button"
                          onClick={() => handleResume(run.id)}
                          disabled={busy !== null}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          断点续跑
                        </button>
                      ) : null}

                      {run.report_id ? (
                        <Link
                          href={`/review/${run.report_id}`}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold"
                        >
                          <FileEdit className="w-3.5 h-3.5" />
                          进入审校
                        </Link>
                      ) : null}

                      {run.status === "PUBLISHED" ? (
                        <Link
                          href={`/reports/${run.slug}`}
                          target="_blank"
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-stone-200 bg-stone-50 hover:bg-stone-100 text-xs font-medium text-zinc-700"
                        >
                          公开页
                          <ExternalLink className="w-3 h-3" />
                        </Link>
                      ) : null}
                    </div>
                  </div>

                  {/* Expanded Step DAG Diagnostics */}
                  {isExpanded ? (
                    <div className="ml-7 rounded-xl border border-stone-200 bg-stone-50/70 p-4 space-y-3">
                      {!detail ? (
                        <div className="text-xs text-zinc-500">加载步骤详情中...</div>
                      ) : detail.steps.length === 0 ? (
                        <div className="text-xs text-zinc-500">尚未创建步骤记录</div>
                      ) : (
                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5">
                          {detail.steps.map((step) => {
                            const isFail = step.status === "FAILED";
                            const isOk = step.status === "SUCCESS";
                            return (
                              <div
                                key={step.step_name}
                                className={`rounded-xl border p-3 text-xs space-y-1.5 ${
                                  isFail
                                    ? "bg-rose-50 border-rose-200"
                                    : isOk
                                      ? "bg-white border-stone-200"
                                      : "bg-stone-100/70 border-stone-200"
                                }`}
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-mono font-bold text-zinc-800">
                                    {step.step_name}
                                  </span>
                                  <span
                                    className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${
                                      isFail
                                        ? "bg-rose-100 text-rose-800"
                                        : isOk
                                          ? "bg-emerald-50 text-emerald-800"
                                          : "bg-stone-200 text-stone-700"
                                    }`}
                                  >
                                    {step.status} · #{step.attempt}
                                  </span>
                                </div>
                                {step.error_category ? (
                                  <div className="text-[11px] text-rose-800 font-semibold font-mono">
                                    {step.error_category}
                                  </div>
                                ) : null}
                                {step.error_summary ? (
                                  <p className="text-[11px] text-rose-700 leading-snug break-words">
                                    {step.error_summary}
                                  </p>
                                ) : null}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
