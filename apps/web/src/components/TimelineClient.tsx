"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowUpRight, ExternalLink, Search } from "lucide-react";

import {
  CLAIM_STATUS_META,
  ENTITY_KIND_META,
  PERSPECTIVE_LABELS,
  formatMetricKey,
  formatNumber,
} from "@/lib/format";
import type { TimelineEntity } from "@/lib/types";

const KINDS = [
  "ALL",
  "SELF_BENCHMARK",
  "POLICY",
  "MARKET_TREND",
  "COMPETITOR",
  "CLINICAL_ADOPTION",
  "TECH_TRACK",
] as const;

export function TimelineClient({
  entities,
  initialKind,
}: {
  entities: TimelineEntity[];
  initialKind?: string;
}) {
  const defaultKind = KINDS.includes(initialKind as (typeof KINDS)[number])
    ? (initialKind as (typeof KINDS)[number])
    : "ALL";
  const [selectedKind, setSelectedKind] = useState<(typeof KINDS)[number]>(defaultKind);
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entities.filter((e) => {
      if (selectedKind !== "ALL" && e.kind !== selectedKind) return false;
      if (!q) return true;
      const hay = [
        e.canonical_name,
        e.summary,
        ...e.aliases,
        ...e.claims.map((c) => c.claim_text),
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }, [entities, selectedKind, query]);

  return (
    <div className="space-y-10">
      {/* Minimalist Sticky Filter & Search Bar */}
      <div className="sticky top-16 z-20 bg-white/95 backdrop-blur-md border-b border-[#e4e6e2] py-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex items-center gap-5 sm:gap-6 overflow-x-auto no-scrollbar -mb-px">
          {KINDS.map((k) => {
            const label = k === "ALL" ? "全部" : ENTITY_KIND_META[k]?.label || k;
            const count =
              k === "ALL" ? entities.length : entities.filter((e) => e.kind === k).length;
            const active = selectedKind === k;
            return (
              <button
                key={k}
                type="button"
                onClick={() => setSelectedKind(k)}
                className={`pb-2 text-sm whitespace-nowrap transition-colors border-b-2 cursor-pointer flex items-baseline gap-1.5 ${
                  active
                    ? "border-[#F37021] text-[#121715] font-semibold"
                    : "border-transparent text-[#58645e] hover:text-[#121715]"
                }`}
              >
                <span>{label}</span>
                <span className="font-numeral text-base text-[#8a948e]">{count}</span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full md:w-64">
          <Search className="w-4 h-4 text-[#8a948e] absolute left-0 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="筛选实体、政策或指标"
            className="w-full pl-6 pr-2 py-1.5 text-sm border-b border-[#d8dcd7] bg-transparent focus:outline-none focus:border-[#121715] placeholder:text-[#96a09a]"
          />
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="py-16 text-center text-sm text-[#58645e]">未找到符合条件的纵向实体记录</div>
      ) : (
        <div className="divide-y divide-[#e4e6e2]">
          {filtered.map((entity) => {
            const kindMeta = ENTITY_KIND_META[entity.kind];
            const unresolvedConflicts = entity.conflicts.filter((cf) => !cf.resolved);

            return (
              <article
                key={entity.id}
                className="py-10 first:pt-2 grid grid-cols-1 lg:grid-cols-12 gap-8 items-start"
              >
                {/* Left 4 cols: Entity Profile Column */}
                <div className="lg:col-span-4 space-y-3 lg:sticky lg:top-36">
                  <div className="flex items-center gap-2 text-xs font-medium text-[#58645e]">
                    <span
                      className={`w-2 h-2 rounded-full ${kindMeta?.dotClass || "bg-[#006b46]"}`}
                    />
                    <span>{kindMeta?.label || entity.kind}</span>
                    {unresolvedConflicts.length > 0 ? (
                      <span className="inline-flex items-center gap-1 text-rose-700 font-semibold ml-2">
                        <AlertTriangle className="w-3 h-3" />
                        {unresolvedConflicts.length} 项争议
                      </span>
                    ) : null}
                  </div>

                  <h2 className="font-serif-display text-2xl font-bold text-[#121715] leading-snug">
                    {entity.canonical_name}
                  </h2>

                  {entity.aliases.length > 0 ? (
                    <div className="text-xs text-[#7c8781]">
                      别名：{entity.aliases.join("、")}
                    </div>
                  ) : null}

                  {entity.summary ? (
                    <p className="text-sm text-[#49554f] leading-[1.8]">{entity.summary}</p>
                  ) : null}

                  {entity.conflicts.length > 0 ? (
                    <div className="pt-2 space-y-2">
                      {entity.conflicts.map((cf) => (
                        <div
                          key={cf.id}
                          className="bg-[#f6f6f3] border-l-2 border-[#F37021] pl-3 py-2 text-xs text-[#3b4640]"
                        >
                          <div className="font-semibold text-[#d6570c]">{cf.conflict_type}</div>
                          <div className="mt-0.5 leading-relaxed">{cf.summary}</div>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>

                {/* Right 8 cols: Clean Chronological Timeline Rail */}
                <div className="lg:col-span-8 relative pl-6 sm:pl-8 space-y-8 before:content-[''] before:absolute before:left-[5px] before:top-2 before:bottom-2 before:w-px before:bg-[#d8dcd7]">
                  {entity.claims.map((claim) => {
                    const statusLabel = CLAIM_STATUS_META[claim.status]?.label || claim.status;
                    const isSuperseded = claim.status === "SUPERSEDED";
                    const metricEntries = claim.metric_json
                      ? Object.entries(claim.metric_json).filter(([, v]) => v !== null)
                      : [];

                    return (
                      <div
                        key={claim.id}
                        className={`relative space-y-3 ${isSuperseded ? "opacity-55" : ""}`}
                      >
                        {/* Precision node */}
                        <span
                          className={`w-[11px] h-[11px] rounded-full border-2 border-white absolute -left-[29px] sm:-left-[37px] top-1.5 ${
                            isSuperseded
                              ? "bg-[#b4bcb7]"
                              : claim.status === "DRAFT_OPINION"
                                ? "bg-[#F37021]"
                                : "bg-[#006b46]"
                          }`}
                        />

                        <div className="flex items-baseline justify-between gap-4 flex-wrap">
                          <div className="flex items-baseline gap-3 flex-wrap text-xs">
                            <span className="font-numeral text-lg font-semibold text-[#121715]">
                              {claim.valid_from}
                              {claim.valid_to ? ` – ${claim.valid_to}` : ""}
                            </span>
                            <span
                              className={`font-medium ${
                                claim.status === "DRAFT_OPINION"
                                  ? "text-[#d6570c]"
                                  : claim.status === "DISPUTED"
                                    ? "text-rose-700"
                                    : isSuperseded
                                      ? "text-[#7c8781]"
                                      : "text-[#006b46]"
                              }`}
                            >
                              {statusLabel}
                            </span>
                            <span className="text-[#8a948e]">
                              {PERSPECTIVE_LABELS[claim.perspective] || claim.perspective}
                            </span>
                          </div>

                          <div className="flex items-center gap-4 text-xs">
                            <Link
                              href={`/reports/${claim.source_slug}`}
                              className="inline-flex items-center gap-0.5 font-medium text-[#121715] hover:text-[#F37021] transition-colors"
                            >
                              {claim.source_slug}
                              <ArrowUpRight className="w-3.5 h-3.5" />
                            </Link>
                            {claim.evidence_url ? (
                              <a
                                href={claim.evidence_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-[#6d7973] hover:text-[#121715] transition-colors"
                              >
                                原文
                                <ExternalLink className="w-3 h-3" />
                              </a>
                            ) : null}
                          </div>
                        </div>

                        <p
                          className={`text-[15px] leading-[1.85] max-w-[66ch] ${
                            isSuperseded ? "line-through text-[#6d7973]" : "text-[#212a26]"
                          }`}
                        >
                          {claim.claim_text}
                        </p>

                        {metricEntries.length > 0 ? (
                          <div className="pt-2 flex flex-wrap gap-x-8 gap-y-3 border-t border-[#eef0ec]">
                            {metricEntries.map(([mk, mv]) => (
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
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
