import Link from "next/link";
import { ArrowRight, Calendar, Compass, GitBranch, Layers, ShieldAlert } from "lucide-react";

import { ReportArchiveClient } from "@/components/ReportArchiveClient";
import { fetchPublicReports, fetchPublicTimeline } from "@/lib/api";
import { ENTITY_KIND_META, formatDateTime } from "@/lib/format";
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
  const kindCounts = {
    POLICY: timeline.filter((e) => e.kind === "POLICY").length,
    COMPETITOR: timeline.filter((e) => e.kind === "COMPETITOR").length,
    CLINICAL_ADOPTION: timeline.filter((e) => e.kind === "CLINICAL_ADOPTION").length,
    SELF_BENCHMARK: timeline.filter((e) => e.kind === "SELF_BENCHMARK").length,
  };
  const totalClaims = timeline.reduce((acc, e) => acc + e.claims.length, 0);

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 sm:py-10 space-y-10">
      {loadError ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>后端 API 暂不可用：{loadError}（请确认 FastAPI 已启动并检查 API_BASE_URL）</span>
        </div>
      ) : null}

      {/* Editorial Hero */}
      <section className="rounded-3xl border border-stone-200/90 bg-white overflow-hidden shadow-xs">
        <div className="grid grid-cols-1 lg:grid-cols-12">
          <div className="lg:col-span-8 p-6 sm:p-8 lg:p-10 space-y-5">
            <div className="inline-flex items-center gap-2 text-xs font-semibold text-teal-800 bg-teal-50 border border-teal-200/80 px-3 py-1 rounded-full">
              <Compass className="w-3.5 h-3.5" />
              政 · 行 · 竞 · 客 · 我 五情公开情报台
            </div>

            {latest ? (
              <>
                <div className="space-y-2">
                  <div className="text-xs font-medium text-zinc-500 flex items-center gap-2 flex-wrap tabular-nums">
                    <span className="uppercase tracking-wider text-teal-700 font-semibold">
                      最新一期
                    </span>
                    <span>·</span>
                    <span>
                      窗口 {latest.window_start} ~ {latest.window_end}
                    </span>
                    <span>·</span>
                    <span className="inline-flex items-center gap-1">
                      <Calendar className="w-3.5 h-3.5" />
                      {formatDateTime(latest.published_at)}
                    </span>
                  </div>
                  <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-zinc-900 leading-tight">
                    {latest.title}
                  </h1>
                </div>

                {latest.summary ? (
                  <p className="text-sm sm:text-[15px] text-zinc-600 leading-relaxed max-w-2xl">
                    {latest.summary}
                  </p>
                ) : null}

                <div className="flex items-center gap-3 pt-1 flex-wrap">
                  <Link
                    href={`/reports/${latest.slug}`}
                    className="inline-flex items-center gap-2 bg-teal-700 hover:bg-teal-800 text-white text-sm font-medium px-5 py-2.5 rounded-xl transition-colors shadow-xs"
                  >
                    阅读本期完整五情报告
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                  <Link
                    href="/timeline"
                    className="inline-flex items-center gap-2 bg-stone-100 hover:bg-stone-200/80 text-zinc-800 text-sm font-medium px-4 py-2.5 rounded-xl transition-colors"
                  >
                    <GitBranch className="w-4 h-4 text-teal-700" />
                    查看纵向演进时间轴
                  </Link>
                </div>
              </>
            ) : (
              <div className="space-y-3">
                <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-zinc-900">
                  九脉 · 健康 AI 行业自动化五情情报站
                </h1>
                <p className="text-sm text-zinc-600 leading-relaxed max-w-2xl">
                  持续追踪健康 AI 行业在政情、行情、竞情、客情及华润三九公开对标（我情）五个维度的关键动态。当前尚未发布首期报告，请登录管理后台启动调研并审校发布。
                </p>
              </div>
            )}
          </div>

          {/* Right Longitudinal Wiki Snapshot Panel */}
          <div className="lg:col-span-4 bg-stone-50/90 border-t lg:border-t-0 lg:border-l border-stone-200/80 p-6 sm:p-8 flex flex-col justify-between gap-6">
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500 flex items-center gap-1.5">
                  <Layers className="w-3.5 h-3.5 text-teal-700" />
                  纵向时序知识台账
                </span>
                <span className="text-xs text-teal-700 font-semibold tabular-nums">
                  {timeline.length} 实体 · {totalClaims} 断言
                </span>
              </div>
              <p className="text-xs text-zinc-500 leading-relaxed">
                每篇终审报告发布后自动增量编译至纵向台账，持续追踪政策状态演进、竞品指标更新与跨月口径冲突。
              </p>

              <div className="grid grid-cols-2 gap-2.5 pt-1">
                {(Object.keys(kindCounts) as Array<keyof typeof kindCounts>).map((k) => {
                  const meta = ENTITY_KIND_META[k];
                  return (
                    <Link
                      key={k}
                      href={`/timeline?kind=${k}`}
                      className="rounded-xl bg-white border border-stone-200/90 px-3 py-2.5 hover:border-teal-600/50 transition-colors"
                    >
                      <div className="text-[11px] text-zinc-500">{meta.label}</div>
                      <div className="text-xl font-bold text-zinc-900 mt-0.5 tabular-nums">
                        {kindCounts[k]}
                      </div>
                    </Link>
                  );
                })}
              </div>
            </div>

            <Link
              href="/timeline"
              className="text-xs font-semibold text-teal-700 hover:text-teal-900 inline-flex items-center gap-1"
            >
              进入完整纵向演进视图 <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </section>

      {/* Report Archive with Filter */}
      <ReportArchiveClient reports={reports} />
    </div>
  );
}
