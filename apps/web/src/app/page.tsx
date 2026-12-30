import Link from "next/link";
import { ArrowUpRight, ShieldAlert } from "lucide-react";

import { HomePulseDesk } from "@/components/HomePulseDesk";
import { IssueCoverArtwork } from "@/components/IssueCoverArtwork";
import { ReportArchiveClient } from "@/components/ReportArchiveClient";
import { fetchPublicReports, fetchPublicTimeline } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { PublicReportSummary, TimelineEntity } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  let reports: PublicReportSummary[] = [];
  let timeline: TimelineEntity[] = [];
  let loadError: string | null = null;

  try {
    [reports, timeline] = await Promise.all([fetchPublicReports(), fetchPublicTimeline()]);
  } catch (err) {
    loadError = err instanceof Error ? err.message : "无法连接到九脉后端服务";
  }

  const latest = reports[0] ?? null;
  const totalClaims = timeline.reduce((acc, e) => acc + e.claims.length, 0);

  const [issueYear, issueMonth] = latest
    ? latest.window_start.split("-").slice(0, 2)
    : ["2026", "00"];

  return (
    <div className="bg-white">
      {/* Sunlit Architectural Monograph Front Page */}
      <section className="max-w-6xl mx-auto px-5 sm:px-8 pt-10 pb-16 sm:pt-14 sm:pb-20">
        {loadError ? (
          <div className="mb-8 border-l-2 border-rose-600 bg-rose-50/70 px-4 py-3 text-sm text-rose-900 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            <span>后端 API 暂不可用：{loadError}（请检查 FastAPI 与 API_BASE_URL）</span>
          </div>
        ) : null}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-center">
          {/* Left 7 Columns: Editorial Headline & Restrained Reading Entry */}
          <div className="lg:col-span-7 space-y-7 reveal-1">
            {latest ? (
              <>
                <div className="flex items-center gap-3 text-xs text-[#58645e]">
                  <span className="inline-block w-2 h-2 rounded-full bg-[#F37021]" />
                  <span className="font-medium text-[#121715]">
                    {latest.run_type === "MONTHLY" ? "最新一期月度五情报告" : "最新专题调研"}
                  </span>
                  <span className="text-[#c5cbc7]">/</span>
                  <span className="tabular-nums">
                    {latest.window_start} 至 {latest.window_end}
                  </span>
                </div>

                <h1 className="font-serif-display text-3xl sm:text-[42px] font-bold text-[#121715] leading-[1.24] tracking-tight">
                  {latest.title}
                </h1>

                {latest.summary ? (
                  <p className="text-[15px] sm:text-base text-[#49554f] leading-[1.9] max-w-[58ch]">
                    {latest.summary}
                  </p>
                ) : null}

                <div className="flex items-center gap-6 pt-2 flex-wrap">
                  <Link
                    href={`/reports/${latest.slug}`}
                    className="inline-flex items-center gap-2 bg-[#F37021] hover:bg-[#d6570c] text-white text-sm font-medium px-6 py-3 rounded-[8px] transition-colors"
                  >
                    阅读本期报告
                    <ArrowUpRight className="w-4 h-4" />
                  </Link>
                  <Link
                    href="/timeline"
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-[#121715] hover:text-[#006b46] border-b border-[#121715]/30 hover:border-[#006b46] pb-0.5 transition-colors"
                  >
                    查看纵向演进台账
                  </Link>
                </div>

                <div className="pt-6 border-t border-[#e4e6e2] flex flex-wrap items-center gap-x-8 gap-y-2 text-xs text-[#6d7973]">
                  <span>
                    刊发时间 <strong className="font-medium text-[#121715] ml-1 tabular-nums">{formatDateTime(latest.published_at)}</strong>
                  </span>
                  <span>
                    观察维度 <strong className="font-medium text-[#121715] ml-1">政情、行情、竞情、客情、我情</strong>
                  </span>
                </div>
              </>
            ) : (
              <div className="space-y-5">
                <h1 className="font-serif-display text-3xl sm:text-4xl font-bold text-[#121715] leading-tight">
                  面向华润三九的健康 AI 行业五情情报站
                </h1>
                <p className="text-base text-[#58645e] leading-relaxed max-w-[56ch]">
                  按月追踪健康 AI 领域的政策审评、资本与行业趋势、头部厂商动态、临床支付演变以及华润三九公开对标进展。
                </p>
                <Link
                  href="/admin/runs"
                  className="inline-flex items-center gap-2 bg-[#F37021] hover:bg-[#d6570c] text-white text-sm font-medium px-6 py-3 rounded-[8px] transition-colors"
                >
                  进入审校后台启动首期调研
                  <ArrowUpRight className="w-4 h-4" />
                </Link>
              </div>
            )}
          </div>

          {/* Right 5 Columns: Singular Sculptural CR Lattice Monograph Cover */}
          <div className="lg:col-span-5 reveal-2">
            <IssueCoverArtwork
              slug={latest?.slug ?? null}
              issueYear={issueYear}
              issueMonth={issueMonth}
              entityCount={timeline.length}
              claimCount={totalClaims}
              reportCount={reports.length}
            />
          </div>
        </div>
      </section>

      {/* Interactive Five-Pulse Live Editorial Index */}
      <div className="reveal-3">
        <HomePulseDesk entities={timeline} />
      </div>

      {/* Architectural Published Issues Archive */}
      <ReportArchiveClient reports={reports} />
    </div>
  );
}
