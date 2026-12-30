"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";

import {
  CLAIM_STATUS_META,
  ENTITY_KIND_META,
  formatMetricKey,
  formatNumber,
} from "@/lib/format";
import type { TimelineEntity } from "@/lib/types";

const PULSE_TABS = [
  { key: "SELF_BENCHMARK", label: "我情 华润三九" },
  { key: "POLICY", label: "政情 政策法规" },
  { key: "MARKET_TREND", label: "行情 市场商业化" },
  { key: "COMPETITOR", label: "竞情 核心厂商" },
  { key: "CLINICAL_ADOPTION", label: "客情 临床用户" },
  { key: "TECH_TRACK", label: "技术与赛道" },
] as const;

const AUTO_ADVANCE_MS = 7000;

export function HomePulseDesk({ entities }: { entities: TimelineEntity[] }) {
  const populatedKeys = useMemo(
    () => PULSE_TABS.filter((t) => entities.some((e) => e.kind === t.key)).map((t) => t.key),
    [entities]
  );

  const [activeKind, setActiveKind] = useState<string>(populatedKeys[0] || "SELF_BENCHMARK");
  const [pausedByHover, setPausedByHover] = useState<boolean>(false);

  const isRunning = !pausedByHover && populatedKeys.length > 1;

  useEffect(() => {
    if (!isRunning) return;
    const timer = window.setInterval(() => {
      setActiveKind((curr) => {
        const idx = populatedKeys.indexOf(curr as (typeof populatedKeys)[number]);
        const nextIdx = idx === -1 ? 0 : (idx + 1) % populatedKeys.length;
        return populatedKeys[nextIdx];
      });
    }, AUTO_ADVANCE_MS);
    return () => window.clearInterval(timer);
  }, [isRunning, populatedKeys]);

  const tickerItems = useMemo(() => {
    return entities
      .filter((e) => e.claims.length > 0)
      .slice(0, 12)
      .map((e) => {
        const latest = e.claims[0];
        const meta = ENTITY_KIND_META[e.kind];
        return {
          id: e.id,
          kind: e.kind,
          kindLabel: meta?.short || e.kind,
          dotClass: meta?.dotClass || "bg-[#006b46]",
          name: e.canonical_name,
          date: latest?.valid_from || "",
          snippet: (latest?.claim_text || e.summary || "").slice(0, 44),
        };
      });
  }, [entities]);

  const visibleEntities = entities.filter((e) => e.kind === activeKind);

  function stepTab(delta: number) {
    const keys = populatedKeys.length > 0 ? populatedKeys : PULSE_TABS.map((t) => t.key);
    const idx = keys.indexOf(activeKind as (typeof keys)[number]);
    const nextIdx = ((idx === -1 ? 0 : idx) + delta + keys.length) % keys.length;
    setActiveKind(keys[nextIdx]);
  }

  return (
    <section
      className="bg-[#f6f6f3] border-y border-[#e4e6e2]"
      onMouseEnter={() => setPausedByHover(true)}
      onMouseLeave={() => setPausedByHover(false)}
    >
      {/* Continuous Rolling Live Signal Ticker */}
      {tickerItems.length > 0 ? (
        <div className="border-b border-[#e4e6e2] bg-white/80 overflow-hidden">
          <div className="max-w-6xl mx-auto px-5 sm:px-8 flex items-center gap-4 h-11">
            <span className="shrink-0 inline-flex items-center gap-1.5 text-xs font-semibold text-[#121715] pr-3 border-r border-[#e4e6e2]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#F37021]" />
              实时脉搏
            </span>
            <div className="relative flex-1 overflow-hidden [mask-image:linear-gradient(to_right,transparent,black_3%,black_97%,transparent)]">
              <div className="animate-pulse-ticker items-center gap-8">
                {[...tickerItems, ...tickerItems].map((item, idx) => (
                  <Link
                    key={`${item.id}-${idx}`}
                    href={`/timeline?kind=${item.kind}`}
                    className="inline-flex items-center gap-2 text-xs text-[#49554f] hover:text-[#121715] transition-colors whitespace-nowrap"
                  >
                    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${item.dotClass}`} />
                    <span className="font-semibold text-[#121715]">{item.name}</span>
                    <span className="text-[#6d7973]">{item.snippet}…</span>
                    {item.date ? (
                      <span className="text-[#96a09a] tabular-nums">{item.date}</span>
                    ) : null}
                  </Link>
                ))}
              </div>
            </div>
          </div>
        </div>
      ) : null}

      <div className="max-w-6xl mx-auto px-5 sm:px-8 py-12 sm:py-16 space-y-8">
        {/* Row 1: Clean Section Header + Playback & Navigation Controls */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div className="space-y-1">
            <h2 className="font-serif-display text-2xl sm:text-[26px] font-bold text-[#121715] tracking-tight">
              五情焦点实况
            </h2>
            <p className="text-sm text-[#58645e]">
              直接同步自已发布报告的纵向时序台账，悬停即停，可自动轮播或自由切换维度
            </p>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto">
            <button
              type="button"
              onClick={() => stepTab(-1)}
              aria-label="上一个维度"
              className="p-1.5 rounded-[6px] border border-[#d8dcd7] bg-white hover:border-[#121715] text-[#121715] transition-colors cursor-pointer"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => stepTab(1)}
              aria-label="下一个维度"
              className="p-1.5 rounded-[6px] border border-[#d8dcd7] bg-white hover:border-[#121715] text-[#121715] transition-colors cursor-pointer"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Row 2: Dedicated Full-Width 6-Tab Rail (Zero clipping, zero native scrollbar) */}
        <div className="border-b border-[#d8dcd7] overflow-x-auto no-scrollbar">
          <div className="flex items-center justify-between min-w-max gap-6 sm:gap-8">
            {PULSE_TABS.map((tab) => {
              const count = entities.filter((e) => e.kind === tab.key).length;
              const active = activeKind === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveKind(tab.key)}
                  className={`relative pb-3.5 text-sm whitespace-nowrap transition-colors cursor-pointer flex items-baseline gap-1.5 ${
                    active ? "text-[#121715] font-semibold" : "text-[#58645e] hover:text-[#121715]"
                  }`}
                >
                  <span>{tab.label}</span>
                  <span className="font-numeral text-base text-[#8a948e]">{count}</span>

                  {/* Active underline + smooth auto-advance progress bar */}
                  {active ? (
                    <span className="absolute left-0 right-0 bottom-0 h-[2px] bg-[#d8dcd7] overflow-hidden">
                      <span
                        key={`${activeKind}-${isRunning ? "run" : "hold"}`}
                        className={`block h-full w-full bg-[#F37021] ${
                          isRunning ? "animate-tab-progress" : ""
                        }`}
                      />
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </div>

        {/* Row 3: Animated Editorial Rows for Active Dimension */}
        <div key={activeKind} className="animate-panel-slide">
          {visibleEntities.length === 0 ? (
            <p className="text-sm text-[#58645e] py-6">当前维度尚未收录已发布实体。</p>
          ) : (
            <div className="divide-y divide-[#dde0dc]">
              {visibleEntities.slice(0, 5).map((entity) => {
                const topClaim = entity.claims[0];
                const statusLabel = topClaim
                  ? CLAIM_STATUS_META[topClaim.status]?.label || topClaim.status
                  : null;
                const metrics = topClaim?.metric_json
                  ? Object.entries(topClaim.metric_json)
                      .filter(([, v]) => v !== null)
                      .slice(0, 3)
                  : [];

                return (
                  <div
                    key={entity.id}
                    className="py-6 grid grid-cols-1 lg:grid-cols-12 gap-4 lg:gap-8 items-start"
                  >
                    <div className="lg:col-span-4 space-y-1.5">
                      <div className="flex items-center gap-2.5 text-xs text-[#58645e]">
                        <span className="tabular-nums">{topClaim?.valid_from || "最新"}</span>
                        {statusLabel ? (
                          <span
                            className={
                              topClaim?.status === "DRAFT_OPINION"
                                ? "text-[#d6570c] font-medium"
                                : "text-[#006b46] font-medium"
                            }
                          >
                            {statusLabel}
                          </span>
                        ) : null}
                      </div>
                      <h3 className="font-serif-display text-lg font-bold text-[#121715] leading-snug">
                        {entity.canonical_name}
                      </h3>
                      {entity.aliases.length > 0 ? (
                        <div className="text-xs text-[#7c8781]">
                          {entity.aliases.slice(0, 3).join("、")}
                        </div>
                      ) : null}
                    </div>

                    <div className="lg:col-span-8 space-y-4">
                      {topClaim ? (
                        <p className="text-[15px] text-[#26302b] leading-[1.8] max-w-3xl">
                          {topClaim.claim_text}
                        </p>
                      ) : null}

                      <div className="flex flex-wrap items-end justify-between gap-4">
                        {metrics.length > 0 ? (
                          <div className="flex flex-wrap items-baseline gap-x-7 gap-y-2">
                            {metrics.map(([mk, mv]) => (
                              <div key={mk} className="space-y-0.5">
                                <div className="font-numeral text-2xl font-semibold text-[#006b46] leading-none">
                                  {typeof mv === "number" ? formatNumber(mv) : String(mv)}
                                </div>
                                <div className="text-[11px] text-[#6d7973]">
                                  {formatMetricKey(mk)}
                                </div>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div />
                        )}

                        <Link
                          href={`/timeline?kind=${entity.kind}`}
                          className="inline-flex items-center gap-1 text-xs font-medium text-[#121715] hover:text-[#F37021] transition-colors"
                        >
                          查看完整脉络
                          <ArrowUpRight className="w-3.5 h-3.5" />
                        </Link>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="pt-2 flex justify-end">
          <Link
            href={`/timeline?kind=${activeKind}`}
            className="inline-flex items-center gap-1.5 text-sm font-medium text-[#006b46] hover:text-[#F37021] transition-colors"
          >
            打开完整纵向演进台账
            <ArrowUpRight className="w-4 h-4" />
          </Link>
        </div>
      </div>
    </section>
  );
}
