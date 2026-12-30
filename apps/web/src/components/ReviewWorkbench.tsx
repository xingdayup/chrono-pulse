"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Eye,
  FileSearch,
  Image as ImageIcon,
  RefreshCw,
  Save,
  Send,
  XCircle,
} from "lucide-react";

import { MarkdownView } from "@/components/MarkdownView";
import {
  PERSPECTIVE_LABELS,
  RUN_STATUS_META,
  WIKI_STATUS_META,
  formatDateTime,
} from "@/lib/format";
import type { EvidenceAdmin, ReportAdminDetail } from "@/lib/types";

export function ReviewWorkbench({ initialReport }: { initialReport: ReportAdminDetail }) {
  const [report, setReport] = useState<ReportAdminDetail>(initialReport);
  const [markdown, setMarkdown] = useState<string>(initialReport.draft_markdown);
  const [rightTab, setRightTab] = useState<"preview" | "evidence">("preview");
  const [perspFilter, setPerspFilter] = useState<string>("ALL");
  const [gateFilter, setGateFilter] = useState<"ALL" | "PASSED" | "FAILED">("ALL");
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectNote, setRejectNote] = useState(initialReport.review_note || "");
  const [busy, setBusy] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "ok" | "err" | "warn"; text: string } | null>(null);

  const isDirty = markdown !== report.draft_markdown;
  const lineCount = useMemo(() => markdown.split("\n").length, [markdown]);

  const evidenceById = useMemo(() => {
    const map = new Map<number, EvidenceAdmin>();
    for (const ev of report.evidences) map.set(ev.id, ev);
    return map;
  }, [report.evidences]);

  const filteredFindings = useMemo(() => {
    return report.findings.filter((f) => {
      if (perspFilter !== "ALL" && f.perspective !== perspFilter) return false;
      if (gateFilter === "PASSED" && !f.gate_passed) return false;
      if (gateFilter === "FAILED" && f.gate_passed) return false;
      return true;
    });
  }, [report.findings, perspFilter, gateFilter]);

  const passedCount = report.findings.filter((f) => f.gate_passed).length;

  async function reloadLatest() {
    setBusy("reload");
    setBanner(null);
    try {
      const resp = await fetch(`/api/admin/reports/${report.id}`, { cache: "no-store" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "重新加载失败");
      setReport(data);
      setMarkdown(data.draft_markdown);
      setBanner({ kind: "ok", text: `已同步最新草稿 v${data.draft_version}` });
    } catch (err) {
      setBanner({ kind: "err", text: err instanceof Error ? err.message : "重新加载失败" });
    } finally {
      setBusy(null);
    }
  }

  async function saveDraftInternal(): Promise<ReportAdminDetail | null> {
    const resp = await fetch(`/api/admin/reports/${report.id}/draft`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        markdown,
        expected_version: report.draft_version,
      }),
    });
    const data = await resp.json().catch(() => ({}));
    if (resp.status === 409) {
      setBanner({
        kind: "warn",
        text: `草稿版本冲突（${data.detail || "其他会话已修改"}），请先点击“重新加载”后再保存。`,
      });
      return null;
    }
    if (!resp.ok) {
      setBanner({ kind: "err", text: data.detail || "保存草稿失败" });
      return null;
    }
    setReport(data);
    setMarkdown(data.draft_markdown);
    return data;
  }

  async function handleSaveDraft() {
    setBusy("save");
    setBanner(null);
    try {
      const updated = await saveDraftInternal();
      if (updated) {
        setBanner({ kind: "ok", text: `草稿已保存（v${updated.draft_version}）` });
      }
    } finally {
      setBusy(null);
    }
  }

  async function handlePublish() {
    setBusy("publish");
    setBanner(null);
    try {
      let current = report;
      if (isDirty) {
        const saved = await saveDraftInternal();
        if (!saved) return;
        current = saved;
      }
      const resp = await fetch(`/api/admin/reports/${current.id}/publish`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_version: current.draft_version }),
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.status === 409) {
        setBanner({
          kind: "warn",
          text: `发布版本冲突：${data.detail || "请重新加载后重试"}`,
        });
        return;
      }
      if (!resp.ok) {
        setBanner({ kind: "err", text: data.detail || "发布失败" });
        return;
      }
      setReport(data);
      setMarkdown(data.draft_markdown);
      setBanner({
        kind: "ok",
        text: `已正式发布 v${data.published_version}！公开站已实时上线，纵向 Wiki 正在后台增量同步。`,
      });
    } finally {
      setBusy(null);
    }
  }

  async function handleReject() {
    setBusy("reject");
    setBanner(null);
    try {
      const resp = await fetch(`/api/admin/reports/${report.id}/reject`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          note: rejectNote,
          expected_version: report.draft_version,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setBanner({ kind: "err", text: data.detail || "驳回失败" });
        return;
      }
      setReport(data);
      setRejectOpen(false);
      setBanner({ kind: "ok", text: "已标记为暂不发布（草稿保留，后续可随时修改后重新发布）。" });
    } finally {
      setBusy(null);
    }
  }

  async function handleManualWikiSync() {
    setBusy("wiki");
    setBanner(null);
    try {
      const resp = await fetch(`/api/admin/reports/${report.id}/wiki-sync`, { method: "POST" });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setBanner({ kind: "err", text: data.detail || "Wiki 编译失败" });
        return;
      }
      await reloadLatest();
      setBanner({
        kind: "ok",
        text: `Wiki 重编完成：更新 ${data.entities_touched} 个实体、写入 ${data.claims_inserted} 条断言、替代 ${data.claims_superseded} 条、记录 ${data.conflicts_recorded} 项冲突。`,
      });
    } finally {
      setBusy(null);
    }
  }

  const stMeta = RUN_STATUS_META[report.status] || {
    label: report.status,
    className: "bg-stone-100 text-stone-700 border-stone-200",
  };
  const wikiMeta = WIKI_STATUS_META[report.wiki_sync_status] || {
    label: report.wiki_sync_status,
    className: "bg-stone-100 text-stone-600 border-stone-200",
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-4">
      {/* Top Action Header */}
      <div className="rounded-2xl border border-stone-200/90 bg-white p-4 sm:p-5 space-y-3 shadow-xs">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 flex-wrap text-xs">
              <span className={`px-2.5 py-0.5 rounded-full font-semibold border ${stMeta.className}`}>
                {stMeta.label}
              </span>
              <span className={`px-2.5 py-0.5 rounded-full font-medium border ${wikiMeta.className}`}>
                {wikiMeta.label}
              </span>
              <span className="font-mono text-zinc-500 tabular-nums">
                草稿 v{report.draft_version}
              </span>
              {report.published_version > 0 ? (
                <span className="font-mono text-teal-700 tabular-nums">
                  已发布 v{report.published_version}（{formatDateTime(report.published_at)}）
                </span>
              ) : null}
              {isDirty ? (
                <span className="text-amber-700 font-semibold">● 有未保存修改</span>
              ) : null}
            </div>
            <h1 className="text-lg sm:text-xl font-bold text-zinc-900">{report.title}</h1>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {report.status === "PUBLISHED" ? (
              <Link
                href={`/reports/${report.slug}`}
                target="_blank"
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-stone-200 bg-stone-50 hover:bg-stone-100 text-xs font-medium text-zinc-700"
              >
                公开页
                <ExternalLink className="w-3.5 h-3.5" />
              </Link>
            ) : null}

            <button
              type="button"
              onClick={reloadLatest}
              disabled={busy !== null}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-stone-200 bg-white hover:bg-stone-50 text-xs font-medium text-zinc-700 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy === "reload" ? "animate-spin" : ""}`} />
              刷新
            </button>

            <button
              type="button"
              onClick={handleSaveDraft}
              disabled={busy !== null || !isDirty}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-zinc-300 bg-white hover:bg-stone-50 text-xs font-semibold text-zinc-800 cursor-pointer disabled:opacity-45"
            >
              <Save className="w-3.5 h-3.5" />
              {busy === "save" ? "保存中..." : "保存草稿"}
            </button>

            <button
              type="button"
              onClick={() => setRejectOpen((v) => !v)}
              disabled={busy !== null}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 text-xs font-semibold text-rose-800 cursor-pointer disabled:opacity-50"
            >
              <XCircle className="w-3.5 h-3.5" />
              暂不发布
            </button>

            <button
              type="button"
              onClick={handlePublish}
              disabled={busy !== null}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 shadow-xs"
            >
              <Send className="w-3.5 h-3.5" />
              {busy === "publish"
                ? "发布中..."
                : report.status === "PUBLISHED"
                  ? "保存并覆盖发布"
                  : "审核通过并发布"}
            </button>
          </div>
        </div>

        {/* Reject Note Inline Drawer */}
        {rejectOpen ? (
          <div className="pt-3 border-t border-stone-200 flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            <input
              type="text"
              value={rejectNote}
              onChange={(e) => setRejectNote(e.target.value)}
              placeholder="填写暂不发布备注（可选，例如：需补充某条政策口径）"
              className="flex-1 px-3 py-2 text-xs rounded-xl border border-stone-300 focus:outline-none focus:border-rose-500"
            />
            <button
              type="button"
              onClick={handleReject}
              disabled={busy !== null}
              className="px-4 py-2 rounded-xl bg-rose-700 hover:bg-rose-800 text-white text-xs font-semibold cursor-pointer"
            >
              确认暂不发布
            </button>
          </div>
        ) : null}

        {/* Wiki Sync Error / Manual Trigger */}
        {report.status === "PUBLISHED" ? (
          <div className="pt-2 border-t border-stone-100 flex items-center justify-between gap-3 flex-wrap text-xs">
            <div className="text-zinc-500">
              {report.wiki_sync_error ? (
                <span className="text-rose-700 font-medium">
                  Wiki 同步异常：{report.wiki_sync_error}
                </span>
              ) : (
                <span>
                  覆盖发布会自动回滚本期旧 Wiki 增量并重新编译；也可在此手动同步重编。
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={handleManualWikiSync}
              disabled={busy !== null}
              className="inline-flex items-center gap-1 text-teal-700 hover:text-teal-900 font-semibold cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy === "wiki" ? "animate-spin" : ""}`} />
              {busy === "wiki" ? "Wiki 编译中（约 1~3 分钟）..." : "手动重编 Wiki"}
            </button>
          </div>
        ) : null}

        {banner ? (
          <div
            className={`rounded-xl px-3.5 py-2.5 text-xs flex items-center gap-2 border ${
              banner.kind === "ok"
                ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                : banner.kind === "warn"
                  ? "bg-amber-50 border-amber-200 text-amber-900"
                  : "bg-rose-50 border-rose-200 text-rose-900"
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
      </div>

      {/* Main Split Pane: Left Editor | Right Preview / Evidence Drawer */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        {/* Left: Markdown Source Editor */}
        <section className="rounded-2xl border border-stone-200/90 bg-white overflow-hidden flex flex-col">
          <div className="px-4 py-2.5 border-b border-stone-200 bg-stone-50 flex items-center justify-between text-xs">
            <span className="font-semibold text-zinc-700">Markdown 源码编辑</span>
            <span className="font-mono text-zinc-400 tabular-nums">
              {lineCount} 行 · {markdown.length} 字
            </span>
          </div>
          <textarea
            value={markdown}
            onChange={(e) => setMarkdown(e.target.value)}
            spellCheck={false}
            className="w-full min-h-[72vh] p-4 font-mono text-[13px] leading-relaxed text-zinc-800 bg-white focus:outline-none resize-y"
          />
        </section>

        {/* Right: Tabbed Preview & Evidence Audit */}
        <section className="rounded-2xl border border-stone-200/90 bg-white overflow-hidden flex flex-col">
          <div className="px-3 py-2 border-b border-stone-200 bg-stone-50 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setRightTab("preview")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  rightTab === "preview"
                    ? "bg-white text-teal-800 shadow-2xs border border-stone-200"
                    : "text-zinc-500 hover:text-zinc-800"
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                实时渲染预览
              </button>
              <button
                type="button"
                onClick={() => setRightTab("evidence")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  rightTab === "evidence"
                    ? "bg-white text-teal-800 shadow-2xs border border-stone-200"
                    : "text-zinc-500 hover:text-zinc-800"
                }`}
              >
                <FileSearch className="w-3.5 h-3.5" />
                证据与门禁核对 ({passedCount}/{report.findings.length})
              </button>
            </div>
            <span className="text-[11px] text-zinc-400 hidden sm:inline">
              裁剪图表仅在本审校页可见
            </span>
          </div>

          <div className="p-5 sm:p-6 max-h-[72vh] overflow-y-auto">
            {rightTab === "preview" ? (
              <MarkdownView content={markdown} />
            ) : (
              <div className="space-y-4">
                {/* Filter controls */}
                <div className="flex items-center justify-between gap-2 flex-wrap pb-3 border-b border-stone-100">
                  <select
                    value={perspFilter}
                    onChange={(e) => setPerspFilter(e.target.value)}
                    className="text-xs rounded-lg border border-stone-200 px-2.5 py-1.5 bg-stone-50"
                  >
                    <option value="ALL">全部五情视角</option>
                    {Object.entries(PERSPECTIVE_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>

                  <div className="flex items-center gap-1 text-xs">
                    {(["ALL", "PASSED", "FAILED"] as const).map((g) => (
                      <button
                        key={g}
                        type="button"
                        onClick={() => setGateFilter(g)}
                        className={`px-2.5 py-1 rounded-md border cursor-pointer ${
                          gateFilter === g
                            ? "bg-zinc-900 text-white border-zinc-900"
                            : "bg-white text-zinc-600 border-stone-200"
                        }`}
                      >
                        {g === "ALL" ? "全部" : g === "PASSED" ? "门禁通过" : "被拦截"}
                      </button>
                    ))}
                  </div>
                </div>

                {filteredFindings.length === 0 ? (
                  <p className="text-xs text-zinc-500 text-center py-8">当前筛选条件下无 Finding</p>
                ) : (
                  <div className="space-y-3">
                    {filteredFindings.map((finding) => {
                      const linkedEvs = finding.evidence_ids
                        .map((eid) => evidenceById.get(eid))
                        .filter((e): e is EvidenceAdmin => Boolean(e));

                      return (
                        <div
                          key={finding.id}
                          className={`rounded-xl border p-4 space-y-2.5 ${
                            finding.gate_passed
                              ? "border-stone-200 bg-white"
                              : "border-rose-200/80 bg-rose-50/30"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 flex-wrap text-[11px]">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="font-semibold text-teal-800 bg-teal-50 border border-teal-200 px-2 py-0.5 rounded-full">
                                {PERSPECTIVE_LABELS[finding.perspective] || finding.perspective}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-full font-semibold border ${
                                  finding.gate_passed
                                    ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                                    : "bg-rose-50 text-rose-800 border-rose-200"
                                }`}
                              >
                                {finding.gate_passed ? "通过门禁" : "门禁拦截"}
                              </span>
                              <span className="text-zinc-400 tabular-nums">
                                影响：{finding.impact_level} · 置信度{" "}
                                {Math.round(finding.confidence * 100)}%
                              </span>
                            </div>
                          </div>

                          <div className="text-sm font-semibold text-zinc-900">
                            {finding.statement}
                          </div>
                          <p className="text-xs text-zinc-600 leading-relaxed">{finding.analysis}</p>

                          {finding.gate_reason ? (
                            <div className="text-[11px] text-zinc-500 bg-stone-50 rounded-lg px-2.5 py-1.5 border border-stone-200/70">
                              门禁说明：{finding.gate_reason}
                            </div>
                          ) : null}

                          {linkedEvs.length > 0 ? (
                            <div className="space-y-2 pt-1">
                              {linkedEvs.map((ev) => (
                                <div
                                  key={ev.id}
                                  className="rounded-lg bg-stone-50/90 border border-stone-200/80 p-3 space-y-1.5 text-xs"
                                >
                                  <div className="flex items-start justify-between gap-2">
                                    <a
                                      href={ev.url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="font-medium text-teal-800 hover:underline inline-flex items-center gap-1 break-all"
                                    >
                                      {ev.title}
                                      <ExternalLink className="w-3 h-3 shrink-0" />
                                    </a>
                                    <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white border border-stone-200 text-zinc-500 shrink-0">
                                      {ev.source_type}
                                    </span>
                                  </div>
                                  <div className="text-[11px] text-zinc-500 flex items-center gap-2 flex-wrap">
                                    {ev.publisher ? <span>{ev.publisher}</span> : null}
                                    {ev.published_at ? (
                                      <span className="tabular-nums">{ev.published_at}</span>
                                    ) : ev.date_unknown ? (
                                      <span className="text-amber-700 font-medium">日期未标明</span>
                                    ) : null}
                                    {ev.source_location ? <span>位置：{ev.source_location}</span> : null}
                                  </div>
                                  <blockquote className="text-zinc-700 border-l-2 border-teal-600/50 pl-2.5 italic leading-relaxed">
                                    “{ev.quoted_text}”
                                  </blockquote>
                                  {ev.figure_sha ? (
                                    <div className="pt-2 space-y-1">
                                      <div className="inline-flex items-center gap-1 text-[11px] font-medium text-zinc-600">
                                        <ImageIcon className="w-3.5 h-3.5 text-teal-700" />
                                        受保护裁剪原图（仅审校页可见）
                                      </div>
                                      {/* eslint-disable-next-line @next/next/no-img-element */}
                                      <img
                                        src={`/api/admin/artifacts/${ev.figure_sha}`}
                                        alt={`Evidence figure ${ev.id}`}
                                        className="rounded-lg border border-stone-200 max-h-64 object-contain bg-white"
                                      />
                                    </div>
                                  ) : null}
                                </div>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
