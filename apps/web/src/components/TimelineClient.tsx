"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ExternalLink, FileText, GitCommitHorizontal, Search } from "lucide-react";

import {
  CLAIM_STATUS_META,
  ENTITY_KIND_META,
  PERSPECTIVE_LABELS,
  formatMetricKey,
  formatNumber,
} from "@/lib/format";
import type { TimelineEntity } from "@/lib/types";

const KINDS = ["ALL", "POLICY", "COMPETITOR", "CLINICAL_ADOPTION", "SELF_BENCHMARK"] as const;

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
    <div className="space-y-6">
      {/* Filter + Search Bar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 bg-white border border-stone-200/90 rounded-2xl p-4">
        <div className="flex items-center gap-1.5 flex-wrap">
          {KINDS.map((k) => {
            const label = k === "ALL" ? "全部实体" : ENTITY_KIND_META[k]?.label || k;
            const count =
              k === "ALL" ? entities.length : entities.filter((e) => e.kind === k).length;
            return (
              <button
                key={k}
                type="button"
                onClick={() => setSelectedKind(k)}
                className={`px-3 py-1.5 rounded-full text-xs font-medium border transition-colors cursor-pointer ${
                  selectedKind === k
                    ? "bg-teal-700 text-white border-teal-700"
                    : "bg-stone-50 text-zinc-600 border-stone-200 hover:bg-stone-100"
                }`}
              >
                {label} <span className="opacity-75 ml-1 tabular-nums">{count}</span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full md:w-64">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="检索实体、别名或事实..."
            className="w-full pl-9 pr-3 py-1.5 text-sm rounded-xl border border-stone-200 bg-stone-50/70 focus:bg-white focus:outline-none focus:ring-2 focus:ring-teal-600/20 focus:border-teal-600"
          />
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-white p-12 text-center text-sm text-zinc-500">
          未找到符合条件的纵向实体记录
        </div>
      ) : (
        <div className="space-y-5">
          {filtered.map((entity) => {
            const kindMeta = ENTITY_KIND_META[entity.kind] || {
              label: entity.kind,
              short: entity.kind,
              badgeClass: "bg-stone-100 text-stone-700 border-stone-200",
            };
            const unresolvedConflicts = entity.conflicts.filter((cf) => !cf.resolved);

            return (
              <article
                key={entity.id}
                className="rounded-2xl border border-stone-200/90 bg-white p-5 sm:p-6 space-y-4 shadow-xs"
              >
                {/* Entity Header */}
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 pb-4 border-b border-stone-100">
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${kindMeta.badgeClass}`}
                      >
                        {kindMeta.label}
                      </span>
                      <h2 className="text-lg font-bold text-zinc-900">{entity.canonical_name}</h2>
                      {unresolvedConflicts.length > 0 ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200">
                          <AlertTriangle className="w-3 h-3" />
                          {unresolvedConflicts.length} 项口径争议
                        </span>
                      ) : null}
                    </div>

                    {entity.aliases.length > 0 ? (
                      <div className="text-xs text-zinc-400">
                        别名：{entity.aliases.join(" / ")}
                      </div>
                    ) : null}

                    {entity.summary ? (
                      <p className="text-sm text-zinc-600 leading-relaxed">{entity.summary}</p>
                    ) : null}
                  </div>

                  <span className="text-xs text-zinc-400 tabular-nums shrink-0">
                    共 {entity.claims.length} 条时序断言
                  </span>
                </div>

                {/* Conflicts banner if any */}
                {entity.conflicts.length > 0 ? (
                  <div className="rounded-xl bg-amber-50/70 border border-amber-200/80 px-4 py-3 space-y-1.5">
                    <div className="text-xs font-semibold text-amber-900">演进与冲突记录</div>
                    {entity.conflicts.map((cf) => (
                      <div key={cf.id} className="text-xs text-amber-950 flex items-center gap-2">
                        <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-white border border-amber-200">
                          {cf.conflict_type}
                        </span>
                        <span>{cf.summary}</span>
                        {!cf.resolved ? (
                          <span className="text-rose-700 font-semibold">（未消解）</span>
                        ) : null}
                      </div>
                    ))}
                  </div>
                ) : null}

                {/* Chronological Claims Timeline */}
                <div className="relative pl-5 space-y-4 before:content-[''] before:absolute before:left-[7px] before:top-2 before:bottom-2 before:w-px before:bg-stone-200">
                  {entity.claims.map((claim) => {
                    const stMeta = CLAIM_STATUS_META[claim.status] || {
                      label: claim.status,
                      className: "bg-stone-100 text-stone-700 border-stone-200",
                    };
                    const isSuperseded = claim.status === "SUPERSEDED";
                    const metricEntries = claim.metric_json
                      ? Object.entries(claim.metric_json).filter(([, v]) => v !== null)
                      : [];

                    return (
                      <div
                        key={claim.id}
                        className={`relative rounded-xl border p-4 space-y-2.5 ${
                          isSuperseded
                            ? "border-stone-200/70 bg-stone-50/60 opacity-80"
                            : "border-stone-200/90 bg-[#fcfcfb]"
                        }`}
                      >
                        <GitCommitHorizontal className="w-4 h-4 text-teal-700 bg-white rounded-full absolute -left-[25px] top-4" />

                        <div className="flex items-center justify-between gap-2 flex-wrap text-xs">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-mono font-semibold text-zinc-800 tabular-nums">
                              {claim.valid_from}
                              {claim.valid_to ? ` → ${claim.valid_to}` : " 至今"}
                            </span>
                            <span
                              className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${stMeta.className}`}
                            >
                              {stMeta.label}
                            </span>
                            <span className="text-zinc-400">
                              {PERSPECTIVE_LABELS[claim.perspective] || claim.perspective}
                            </span>
                          </div>

                          <div className="flex items-center gap-3">
                            <Link
                              href={`/reports/${claim.source_slug}`}
                              className="inline-flex items-center gap-1 text-teal-700 hover:text-teal-900 font-medium"
                            >
                              <FileText className="w-3.5 h-3.5" />
                              {claim.source_slug}
                            </Link>
                            {claim.evidence_url ? (
                              <a
                                href={claim.evidence_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-zinc-500 hover:text-zinc-900"
                              >
                                原文
                                <ExternalLink className="w-3 h-3" />
                              </a>
                            ) : null}
                          </div>
                        </div>

                        <p
                          className={`text-sm leading-relaxed ${
                            isSuperseded ? "line-through text-zinc-500" : "text-zinc-800"
                          }`}
                        >
                          {claim.claim_text}
                        </p>

                        {metricEntries.length > 0 ? (
                          <div className="flex items-center gap-2 flex-wrap pt-1">
                            {metricEntries.map(([mk, mv]) => (
                              <div
                                key={mk}
                                className="inline-flex items-baseline gap-1.5 px-2.5 py-1 rounded-lg bg-white border border-stone-200 text-xs"
                              >
                                <span className="text-zinc-500">{formatMetricKey(mk)}</span>
                                <span className="font-semibold text-teal-800 tabular-nums">
                                  {typeof mv === "number" ? formatNumber(mv) : String(mv)}
                                </span>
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
