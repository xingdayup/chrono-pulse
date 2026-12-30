"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";

import { formatDateTime } from "@/lib/format";
import type { PublicReportSummary } from "@/lib/types";

export function ReportArchiveClient({ reports }: { reports: PublicReportSummary[] }) {
  const [filter, setFilter] = useState<"ALL" | "MONTHLY" | "SPECIAL">("ALL");

  const filtered = reports.filter((r) => (filter === "ALL" ? true : r.run_type === filter));
  const monthlyCount = reports.filter((r) => r.run_type === "MONTHLY").length;
  const specialCount = reports.filter((r) => r.run_type === "SPECIAL").length;

  const filterBtn = (key: "ALL" | "MONTHLY" | "SPECIAL", label: string, count: number) => (
    <button
      type="button"
      onClick={() => setFilter(key)}
      className={`text-sm pb-1 transition-colors cursor-pointer border-b-2 ${
        filter === key
          ? "border-[#F37021] text-[#121715] font-semibold"
          : "border-transparent text-[#58645e] hover:text-[#121715]"
      }`}
    >
      {label} <span className="font-numeral text-base text-[#8a948e] ml-0.5">{count}</span>
    </button>
  );

  return (
    <section className="max-w-6xl mx-auto px-5 sm:px-8 py-16 sm:py-20 space-y-8">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-[#e4e6e2] pb-4">
        <div className="space-y-1">
          <h2 className="font-serif-display text-2xl sm:text-[26px] font-bold text-[#121715] tracking-tight">
            历期归档
          </h2>
          <p className="text-sm text-[#58645e]">所有经人工审校发布的月度五情报告与行业专题</p>
        </div>
        <div className="flex items-center gap-6">
          {filterBtn("ALL", "全部", reports.length)}
          {filterBtn("MONTHLY", "月度报告", monthlyCount)}
          {filterBtn("SPECIAL", "专题调研", specialCount)}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="py-12 text-center space-y-2 border-b border-[#e4e6e2]">
          <p className="text-sm font-medium text-[#121715]">当前分类下尚无已刊报告</p>
          <p className="text-xs text-[#58645e]">
            可在审校后台触发月报或通过飞书机器人发起专题调研，终审后将实时出现在此处。
          </p>
        </div>
      ) : (
        <div className="divide-y divide-[#e4e6e2]">
          {filtered.map((rep) => {
            const isMonthly = rep.run_type === "MONTHLY";
            const issuePeriod = rep.window_start.slice(0, 7);
            return (
              <Link
                key={rep.slug}
                href={`/reports/${rep.slug}`}
                className="group py-7 grid grid-cols-1 md:grid-cols-12 gap-4 md:gap-8 items-start transition-colors hover:bg-[#fafaf8] -mx-4 px-4 rounded-lg"
              >
                {/* Left Folio Column */}
                <div className="md:col-span-3 space-y-1">
                  <div className="font-numeral text-2xl font-semibold text-[#121715] leading-none">
                    {issuePeriod}
                  </div>
                  <div className="text-xs text-[#58645e] flex items-center gap-2 pt-1">
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        isMonthly ? "bg-[#006b46]" : "bg-[#F37021]"
                      }`}
                    />
                    <span>{isMonthly ? "月度五情报告" : "会议与事件专题"}</span>
                  </div>
                  <div className="text-xs text-[#8a948e] tabular-nums">
                    窗口 {rep.window_start} 至 {rep.window_end}
                  </div>
                </div>

                {/* Middle Title & Summary */}
                <div className="md:col-span-7 space-y-2">
                  <h3 className="font-serif-display text-xl font-bold text-[#121715] group-hover:text-[#006b46] transition-colors leading-snug">
                    {rep.title}
                  </h3>
                  {rep.summary ? (
                    <p className="text-sm text-[#58645e] leading-relaxed line-clamp-2 max-w-2xl">
                      {rep.summary}
                    </p>
                  ) : null}
                </div>

                {/* Right Date & Open Link */}
                <div className="md:col-span-2 flex md:flex-col items-center md:items-end justify-between gap-2 text-xs">
                  <span className="text-[#8a948e] tabular-nums">
                    {formatDateTime(rep.published_at).split(" ")[0]}
                  </span>
                  <span className="inline-flex items-center gap-1 font-medium text-[#121715] group-hover:text-[#F37021] transition-colors">
                    阅读全文
                    <ArrowUpRight className="w-4 h-4" />
                  </span>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </section>
  );
}
