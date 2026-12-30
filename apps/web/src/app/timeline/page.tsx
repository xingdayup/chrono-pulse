import { ShieldAlert } from "lucide-react";

import { TimelineClient } from "@/components/TimelineClient";
import { fetchPublicTimeline } from "@/lib/api";
import type { TimelineEntity } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function TimelinePage({
  searchParams,
}: {
  searchParams: Promise<{ kind?: string }>;
}) {
  const { kind } = await searchParams;
  let entities: TimelineEntity[] = [];
  let loadError: string | null = null;

  try {
    entities = await fetchPublicTimeline();
  } catch (err) {
    loadError = err instanceof Error ? err.message : "加载纵向时间轴失败";
  }

  const totalClaims = entities.reduce((acc, e) => acc + e.claims.length, 0);
  const totalConflicts = entities.reduce((acc, e) => acc + e.conflicts.length, 0);

  return (
    <div className="bg-white">
      <header className="border-b border-[#e4e6e2] bg-[#fafaf8]">
        <div className="max-w-6xl mx-auto px-5 sm:px-8 py-10 sm:py-14 flex flex-col md:flex-row md:items-end justify-between gap-8">
          <div className="space-y-3 max-w-2xl">
            <h1 className="font-serif-display text-3xl sm:text-[38px] font-bold text-[#121715] tracking-tight leading-tight">
              健康 AI 纵向演进台账
            </h1>
            <p className="text-sm sm:text-[15px] text-[#58645e] leading-[1.85]">
              持续沉淀历期终审报告中的政策规则、竞品数据、临床采纳与华润三九公开布局，追踪征求意见稿转正式发布与跨月指标演进。
            </p>
          </div>

          <div className="flex items-baseline gap-8 sm:gap-10 shrink-0">
            <div>
              <div className="font-numeral text-3xl font-semibold text-[#121715] leading-none">
                {entities.length}
              </div>
              <div className="text-xs text-[#6d7973] mt-1.5">追踪实体</div>
            </div>
            <div>
              <div className="font-numeral text-3xl font-semibold text-[#006b46] leading-none">
                {totalClaims}
              </div>
              <div className="text-xs text-[#6d7973] mt-1.5">时序断言</div>
            </div>
            <div>
              <div className="font-numeral text-3xl font-semibold text-[#F37021] leading-none">
                {totalConflicts}
              </div>
              <div className="text-xs text-[#6d7973] mt-1.5">演进冲突</div>
            </div>
          </div>
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-5 sm:px-8 pb-16">
        {loadError ? (
          <div className="mt-8 border-l-2 border-rose-600 bg-rose-50 px-4 py-3 text-sm text-rose-800 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            <span>{loadError}</span>
          </div>
        ) : (
          <TimelineClient entities={entities} initialKind={kind} />
        )}
      </div>
    </div>
  );
}
