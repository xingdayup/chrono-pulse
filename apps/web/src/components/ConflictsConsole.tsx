"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, ExternalLink, FileEdit, RefreshCw } from "lucide-react";

import { CLAIM_STATUS_META, ENTITY_KIND_META, formatDateTime } from "@/lib/format";
import type { AdminConflict, AdminConflictClaim } from "@/lib/types";

const CONFLICT_TYPE_ZH: Record<string, string> = {
  CONTRADICTION: "口径争议",
  POLICY_UPDATE: "政策演进",
  METRIC_CHANGE: "指标更新",
};

function ClaimCard({
  label,
  claim,
}: {
  label: string;
  claim: AdminConflictClaim;
}) {
  const stMeta = CLAIM_STATUS_META[claim.status] || {
    label: claim.status,
    className: "bg-slate-100 text-slate-600 border-slate-200",
  };
  return (
    <div className="rounded-[8px] border border-[#e4e6e2] bg-[#fafaf8] p-4 space-y-2.5 flex flex-col justify-between">
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2 flex-wrap text-xs">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-[#121715]">{label}</span>
            <span className="font-numeral text-sm font-semibold text-[#121715] tabular-nums">
              {claim.valid_from}
              {claim.valid_to ? ` – ${claim.valid_to}` : ""}
            </span>
          </div>
          <span
            className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${stMeta.className}`}
          >
            {stMeta.label}
          </span>
        </div>

        <p className="text-sm text-[#212a26] leading-relaxed">{claim.claim_text}</p>
      </div>

      <div className="pt-2 border-t border-[#e4e6e2] flex items-center justify-between gap-2 flex-wrap text-xs text-[#58645e]">
        <span className="truncate max-w-[65%]">{claim.source_report_title || claim.source_slug}</span>
        <div className="flex items-center gap-3 shrink-0">
          {claim.source_report_id ? (
            <Link
              href={`/review/${claim.source_report_id}`}
              className="inline-flex items-center gap-1 text-[#006b46] hover:text-[#F37021] font-medium"
            >
              <FileEdit className="w-3 h-3" />
              去改原稿
            </Link>
          ) : null}
          {claim.evidence_url ? (
            <a
              href={claim.evidence_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 hover:text-[#121715]"
            >
              原文
              <ExternalLink className="w-3 h-3" />
            </a>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function ConflictsConsole({ initialConflicts }: { initialConflicts: AdminConflict[] }) {
  const [conflicts, setConflicts] = useState<AdminConflict[]>(initialConflicts);
  const [filter, setFilter] = useState<"ALL" | "OPEN" | "RESOLVED">("ALL");
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const openCount = conflicts.filter((c) => !c.resolved).length;
  const resolvedCount = conflicts.length - openCount;
  const visible = conflicts.filter((c) => {
    if (filter === "OPEN") return !c.resolved;
    if (filter === "RESOLVED") return c.resolved;
    return true;
  });

  async function refreshList() {
    setRefreshing(true);
    try {
      const resp = await fetch("/api/admin/conflicts", { cache: "no-store" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "刷新失败");
      setConflicts(data);
    } catch (err) {
      setBanner({ kind: "err", text: err instanceof Error ? err.message : "刷新冲突列表失败" });
    } finally {
      setRefreshing(false);
    }
  }

  async function handleResolve(
    conflictId: number,
    resolution: "keep_a" | "keep_b" | "keep_both"
  ) {
    setBusyId(conflictId);
    setBanner(null);
    try {
      const resp = await fetch(`/api/admin/conflicts/${conflictId}/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          resolution,
          note: notes[conflictId] || "",
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setBanner({ kind: "err", text: data.detail || "裁决失败" });
        return;
      }
      setConflicts((prev) => prev.map((c) => (c.id === conflictId ? (data as AdminConflict) : c)));
      const label =
        resolution === "keep_a"
          ? "已采纳断言 A（断言 B 归档为已替代）"
          : resolution === "keep_b"
            ? "已采纳断言 B（断言 A 归档为已替代）"
            : "已标记两条断言并行有效（关闭冲突）";
      setBanner({ kind: "ok", text: `冲突 #${conflictId} 裁决完成：${label}，已实时同步公开台账。` });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="max-w-7xl mx-auto px-5 sm:px-8 py-6 space-y-6">
      <div className="border border-[#e4e6e2] bg-white rounded-[10px] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-serif-display text-xl font-bold text-[#121715]">
            纵向台账演进与冲突裁决
          </h1>
          <p className="text-xs text-[#58645e]">
            对跨期检出的口径争议或指标演进进行人工裁决，决定保留哪条现行口径或两者并存；也可点进原稿审校页从源头修订覆盖发布。
          </p>
        </div>

        <button
          type="button"
          onClick={refreshList}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[8px] border border-[#d8dcd7] bg-white hover:border-[#121715] text-xs font-medium text-[#121715] cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
          刷新
        </button>
      </div>

      {banner ? (
        <div
          className={`border-l-2 px-4 py-3 text-xs flex items-center gap-2 ${
            banner.kind === "ok"
              ? "border-[#006b46] bg-emerald-50 text-emerald-900"
              : "border-rose-600 bg-rose-50 text-rose-900"
          }`}
        >
          {banner.kind === "ok" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0" />
          )}
          <span>{banner.text}</span>
        </div>
      ) : null}

      {/* Filter Tabs */}
      <div className="flex items-center gap-6 border-b border-[#e4e6e2]">
        {(
          [
            { key: "ALL", label: "全部", count: conflicts.length },
            { key: "OPEN", label: "待裁决", count: openCount },
            { key: "RESOLVED", label: "已消解", count: resolvedCount },
          ] as const
        ).map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => setFilter(tab.key)}
            className={`pb-3 text-sm border-b-2 transition-colors cursor-pointer flex items-baseline gap-1.5 ${
              filter === tab.key
                ? "border-[#F37021] text-[#121715] font-semibold"
                : "border-transparent text-[#58645e] hover:text-[#121715]"
            }`}
          >
            <span>{tab.label}</span>
            <span className="font-numeral text-base text-[#8a948e]">{tab.count}</span>
          </button>
        ))}
      </div>

      {visible.length === 0 ? (
        <div className="border border-[#e4e6e2] bg-white rounded-[10px] p-12 text-center text-sm text-[#58645e]">
          当前筛选条件下没有冲突或演进记录
        </div>
      ) : (
        <div className="space-y-5">
          {visible.map((cf) => {
            const kindMeta = ENTITY_KIND_META[cf.entity_kind];
            const isBusy = busyId === cf.id;
            return (
              <article
                key={cf.id}
                className="border border-[#e4e6e2] bg-white rounded-[10px] p-5 sm:p-6 space-y-4"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[#eef0ec]">
                  <div className="flex items-center gap-2.5 flex-wrap">
                    <span
                      className={`w-2 h-2 rounded-full ${kindMeta?.dotClass || "bg-[#006b46]"}`}
                    />
                    <span className="text-xs text-[#58645e]">
                      {kindMeta?.label || cf.entity_kind}
                    </span>
                    <h2 className="font-serif-display text-lg font-bold text-[#121715]">
                      {cf.entity_name}
                    </h2>
                    <span
                      className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${
                        cf.resolved
                          ? "bg-emerald-50 text-[#006b46] border-emerald-200"
                          : "bg-rose-50 text-rose-800 border-rose-200"
                      }`}
                    >
                      {CONFLICT_TYPE_ZH[cf.conflict_type] || cf.conflict_type} ·{" "}
                      {cf.resolved ? "已消解" : "待裁决"}
                    </span>
                  </div>
                  <span className="text-xs text-[#8a948e] tabular-nums">
                    #{cf.id} · {formatDateTime(cf.created_at)}
                  </span>
                </div>

                <p className="text-xs sm:text-sm text-[#3b4640] bg-[#f6f6f3] border-l-2 border-[#F37021] px-3.5 py-2.5 leading-relaxed">
                  {cf.summary}
                </p>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <ClaimCard label="断言 A" claim={cf.claim_a} />
                  <ClaimCard label="断言 B" claim={cf.claim_b} />
                </div>

                <div className="pt-2 flex flex-col md:flex-row items-stretch md:items-center justify-between gap-3">
                  <input
                    type="text"
                    value={notes[cf.id] || ""}
                    onChange={(e) => setNotes((prev) => ({ ...prev, [cf.id]: e.target.value }))}
                    placeholder="可选：填写人工裁决说明（例如：已核对国家卫健委原件，以 2025-11 印发为准）"
                    className="flex-1 px-3 py-2 text-xs rounded-[8px] border border-[#d8dcd7] bg-[#fafaf8] focus:bg-white focus:outline-none focus:border-[#121715]"
                  />

                  <div className="flex items-center gap-2 flex-wrap shrink-0">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleResolve(cf.id, "keep_a")}
                      className="px-3.5 py-2 rounded-[8px] bg-[#006b46] hover:bg-[#005235] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                    >
                      以 A 为准
                    </button>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleResolve(cf.id, "keep_b")}
                      className="px-3.5 py-2 rounded-[8px] bg-[#F37021] hover:bg-[#d6570c] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                    >
                      以 B 为准
                    </button>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleResolve(cf.id, "keep_both")}
                      className="px-3.5 py-2 rounded-[8px] border border-[#d8dcd7] bg-white hover:border-[#121715] text-[#121715] text-xs font-medium cursor-pointer disabled:opacity-50"
                    >
                      两者并存
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
