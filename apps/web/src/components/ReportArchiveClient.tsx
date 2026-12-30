"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Calendar, FileText, Sparkles } from "lucide-react";

import { formatDateTime } from "@/lib/format";
import type { PublicReportSummary } from "@/lib/types";

export function ReportArchiveClient({ reports }: { reports: PublicReportSummary[] }) {
  const [filter, setFilter] = useState<"ALL" | "MONTHLY" | "SPECIAL">("ALL");

  const filtered = reports.filter((r) => (filter === "ALL" ? true : r.run_type === filter));

  const tabBtn = (key: "ALL" | "MONTHLY" | "SPECIAL", label: string, count: number) => (
    <button
      type="button"
      onClick={() => setFilter(key)}
      className={`px-3.5 py-1.5 rounded-full text-xs font-medium border transition-colors cursor-pointer ${
        filter === key
          ? "bg-zinc-900 text-white border-zinc-900"
          : "bg-white text-zinc-600 border-stone-200 hover:border-stone-300 hover:text-zinc-900"
      }`}
    >
      {label} <span className="opacity-70 ml-1 tabular-nums">{count}</span>
    </button>
  );

  const monthlyCount = reports.filter((r) => r.run_type === "MONTHLY").length;
  const specialCount = reports.filter((r) => r.run_type === "SPECIAL").length;

  return (
    <section className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-zinc-900 tracking-tight">已发布报告归档</h2>
          <p className="text-xs text-zinc-500 mt-0.5">
            仅展示经双层证据门禁与人工终审发布的公开版本
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {tabBtn("ALL", "全部", reports.length)}
          {tabBtn("MONTHLY", "月度五情报告", monthlyCount)}
          {tabBtn("SPECIAL", "会议与事件专题", specialCount)}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-white/70 p-10 text-center">
          <FileText className="w-8 h-8 text-stone-400 mx-auto mb-3" />
          <p className="text-sm font-medium text-zinc-700">当前分类下暂无已发布报告</p>
          <p className="text-xs text-zinc-500 mt-1">
            可在管理后台触发月报调研并经审校发布后实时上线
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {filtered.map((rep) => (
            <Link
              key={rep.slug}
              href={`/reports/${rep.slug}`}
              className="group rounded-2xl border border-stone-200/90 bg-white p-5 hover:border-teal-600/50 hover:shadow-sm transition-all flex flex-col justify-between gap-4"
            >
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                      rep.run_type === "MONTHLY"
                        ? "bg-teal-50 text-teal-800 border-teal-200"
                        : "bg-amber-50 text-amber-800 border-amber-200"
                    }`}
                  >
                    <Sparkles className="w-3 h-3" />
                    {rep.run_type === "MONTHLY" ? "月度五情" : "专题调研"}
                  </span>
                  <span className="text-xs text-zinc-400 tabular-nums">
                    {rep.window_start} ~ {rep.window_end}
                  </span>
                </div>

                <h3 className="text-base font-bold text-zinc-900 group-hover:text-teal-800 transition-colors leading-snug">
                  {rep.title}
                </h3>

                {rep.summary ? (
                  <p className="text-sm text-zinc-600 line-clamp-3 leading-relaxed">
                    {rep.summary}
                  </p>
                ) : null}
              </div>

              <div className="pt-3 border-t border-stone-100 flex items-center justify-between text-xs text-zinc-500">
                <span className="inline-flex items-center gap-1 tabular-nums">
                  <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                  发布于 {formatDateTime(rep.published_at)}
                </span>
                <span className="inline-flex items-center gap-1 font-medium text-teal-700 group-hover:translate-x-0.5 transition-transform">
                  阅读全文 <ArrowRight className="w-3.5 h-3.5" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
