import { GitBranch, ShieldAlert } from "lucide-react";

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

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 sm:py-10 space-y-6">
      <header className="space-y-2">
        <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-800 bg-teal-50 border border-teal-200 px-3 py-1 rounded-full">
          <GitBranch className="w-3.5 h-3.5" />
          Longitudinal Health-AI Wiki
        </div>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-zinc-900">
          健康 AI 纵向演进台账
        </h1>
        <p className="text-sm text-zinc-600 max-w-3xl leading-relaxed">
          按政策演进线、核心竞品、临床与支付落地、华润三九公开对标四个维度沉淀每期终审事实，自动标注现行有效、征求意见稿、历史替代与口径争议，并可一键溯源至当期报告与原始出处。
        </p>
      </header>

      {loadError ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{loadError}</span>
        </div>
      ) : (
        <TimelineClient entities={entities} initialKind={kind} />
      )}
    </div>
  );
}
