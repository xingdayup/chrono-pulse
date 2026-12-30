import Link from "next/link";
import { notFound } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  ExternalLink,
  GitCompareArrows,
  Layers,
} from "lucide-react";

import { MarkdownView } from "@/components/MarkdownView";
import { fetchPublicReport } from "@/lib/api";
import { ENTITY_KIND_META, formatDateTime } from "@/lib/format";

export const dynamic = "force-dynamic";

const CONFLICT_TYPE_LABELS: Record<string, { label: string; cls: string }> = {
  POLICY_UPDATE: { label: "政策演进", cls: "bg-sky-50 text-sky-800 border-sky-200" },
  METRIC_CHANGE: { label: "指标更新", cls: "bg-teal-50 text-teal-800 border-teal-200" },
  CONTRADICTION: { label: "口径冲突", cls: "bg-rose-50 text-rose-800 border-rose-200" },
};

export default async function PublicReportPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const report = await fetchPublicReport(slug);
  if (!report) {
    notFound();
  }

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-8 sm:py-10 space-y-6">
      <div className="flex items-center justify-between gap-4">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-500 hover:text-zinc-900"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          返回情报首页
        </Link>
        <Link
          href="/timeline"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-teal-700 hover:text-teal-900"
        >
          <Layers className="w-3.5 h-3.5" />
          查看对应纵向台账
        </Link>
      </div>

      {/* Report Header Card */}
      <header className="rounded-3xl border border-stone-200/90 bg-white p-6 sm:p-8 space-y-4 shadow-xs">
        <div className="flex items-center gap-2 flex-wrap text-xs">
          <span
            className={`px-2.5 py-0.5 rounded-full font-semibold border ${
              report.run_type === "MONTHLY"
                ? "bg-teal-50 text-teal-800 border-teal-200"
                : "bg-amber-50 text-amber-800 border-amber-200"
            }`}
          >
            {report.run_type === "MONTHLY" ? "月度五情报告" : "会议与事件专题"}
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-stone-100 text-zinc-600 font-medium tabular-nums">
            v{report.published_version}
          </span>
          <span className="text-zinc-500 tabular-nums">
            研究窗口：{report.window_start} ~ {report.window_end}
          </span>
          <span className="text-zinc-400">·</span>
          <span className="inline-flex items-center gap-1 text-zinc-500 tabular-nums">
            <Calendar className="w-3.5 h-3.5" />
            发布于 {formatDateTime(report.published_at)}
          </span>
        </div>

        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-zinc-900 leading-snug">
          {report.title}
        </h1>

        {report.summary ? (
          <div className="rounded-xl bg-stone-50 border border-stone-200/80 px-4 py-3.5 text-sm text-zinc-700 leading-relaxed">
            <span className="font-semibold text-zinc-900 mr-1.5">核心导读：</span>
            {report.summary}
          </div>
        ) : null}
      </header>

      {/* Cross-Month Changes & Conflicts Box */}
      {report.changes.length > 0 ? (
        <section className="rounded-2xl border border-amber-200/90 bg-amber-50/50 p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-bold text-amber-950">
            <GitCompareArrows className="w-4 h-4 text-amber-700" />
            本期跨月重要变化与口径提醒（{report.changes.length}）
          </div>
          <div className="space-y-2">
            {report.changes.map((chg, idx) => {
              const badge = CONFLICT_TYPE_LABELS[chg.conflict_type] || {
                label: chg.conflict_type,
                cls: "bg-stone-100 text-stone-700 border-stone-200",
              };
              const kindMeta = ENTITY_KIND_META[chg.entity_kind];
              return (
                <div
                  key={idx}
                  className="rounded-xl bg-white border border-amber-200/70 px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${badge.cls}`}
                      >
                        {badge.label}
                      </span>
                      <span className="text-sm font-semibold text-zinc-900">{chg.entity_name}</span>
                      {kindMeta ? (
                        <span className="text-[11px] text-zinc-500">({kindMeta.label})</span>
                      ) : null}
                    </div>
                    <p className="text-xs text-zinc-600 leading-relaxed">{chg.summary}</p>
                  </div>
                  {!chg.resolved ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-rose-700 shrink-0">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      待持续核实
                    </span>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      {/* Main Editorial Markdown Body */}
      <article className="rounded-3xl border border-stone-200/90 bg-white p-6 sm:p-10 shadow-xs">
        <MarkdownView content={report.markdown} />
      </article>

      {/* Traceable Public Sources Section (zero internal paths/artifacts) */}
      {report.sources.length > 0 ? (
        <section className="rounded-3xl border border-stone-200/90 bg-white p-6 sm:p-8 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-zinc-900">
              可追溯公开参考来源清单（{report.sources.length}）
            </h2>
            <span className="text-xs text-zinc-400">全部链接均为公网权威/公开原文</span>
          </div>
          <ol className="space-y-2.5 text-sm">
            {report.sources.map((src, index) => (
              <li
                key={src.url}
                className="flex items-start gap-3 py-2 border-b border-stone-100 last:border-0"
              >
                <span className="text-xs font-mono text-zinc-400 mt-0.5 w-6 shrink-0 tabular-nums">
                  [{index + 1}]
                </span>
                <div className="min-w-0 flex-1 space-y-0.5">
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-medium text-zinc-900 hover:text-teal-700 inline-flex items-center gap-1.5 break-words"
                  >
                    <span>{src.title}</span>
                    <ExternalLink className="w-3.5 h-3.5 shrink-0 text-zinc-400" />
                  </a>
                  <div className="text-xs text-zinc-500 flex items-center gap-2 flex-wrap">
                    {src.publisher ? <span>{src.publisher}</span> : null}
                    {src.published_at ? (
                      <span className="tabular-nums">{src.published_at}</span>
                    ) : src.date_unknown ? (
                      <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200/70 text-[11px]">
                        原文未标注日期
                      </span>
                    ) : null}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </section>
      ) : null}
    </div>
  );
}
