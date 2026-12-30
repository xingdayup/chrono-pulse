"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  KeyRound,
  Save,
  ShieldCheck,
} from "lucide-react";

import { PERSPECTIVE_LABELS, formatDateTime } from "@/lib/format";
import type { AdminSettingsResponse, EffectiveConfig } from "@/lib/types";

function linesToList(text: string): string[] {
  return text
    .split(/[\n,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function listToLines(items: string[]): string {
  return items.join("\n");
}

const SECRET_LABELS: Record<string, string> = {
  deepseek_api_key_configured: "DEEPSEEK_API_KEY",
  tavily_api_key_configured: "TAVILY_API_KEY",
  admin_password_configured: "ADMIN_PASSWORD (≥12位)",
  admin_session_secret_configured: "ADMIN_SESSION_SECRET (≥32位)",
  feishu_app_secret_configured: "FEISHU_APP_SECRET",
  feishu_reviewer_configured: "FEISHU_REVIEWER_OPEN_ID",
};

export function SettingsConsole({ initialData }: { initialData: AdminSettingsResponse }) {
  const [data, setData] = useState<AdminSettingsResponse>(initialData);
  const [schedule, setSchedule] = useState(initialData.config.schedule);
  const [retrieval, setRetrieval] = useState(initialData.config.retrieval);
  const [llm, setLlm] = useState(initialData.config.llm);
  const [clarifier, setClarifier] = useState(initialData.config.clarifier);
  const [feishuOpenIdsText, setFeishuOpenIdsText] = useState(
    listToLines(initialData.config.feishu.allowed_open_ids)
  );
  const [savingSection, setSavingSection] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  async function saveSection(section: keyof EffectiveConfig, value: unknown) {
    setSavingSection(section);
    setFeedback(null);
    try {
      const resp = await fetch(`/api/admin/settings/${section}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          value,
          expected_version: data.versions[section] ?? 0,
        }),
      });
      const updated = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        const msg =
          typeof updated.detail === "string"
            ? updated.detail
            : Array.isArray(updated.detail)
              ? updated.detail.map((e: { msg?: string }) => e.msg).join("; ")
              : "保存失败";
        setFeedback({ kind: "err", text: `[${section}] 保存失败：${msg}` });
        return;
      }
      const next = updated as AdminSettingsResponse;
      setData(next);
      setSchedule(next.config.schedule);
      setRetrieval(next.config.retrieval);
      setLlm(next.config.llm);
      setClarifier(next.config.clarifier);
      setFeishuOpenIdsText(listToLines(next.config.feishu.allowed_open_ids));
      setFeedback({
        kind: "ok",
        text:
          section === "schedule"
            ? `月度调度已保存（v${next.versions.schedule}）并即时热生效！`
            : `配置分区 [${section}] 已保存（v${next.versions[section]}）。`,
      });
    } finally {
      setSavingSection(null);
    }
  }

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Header + Live Scheduler Status */}
      <div className="rounded-2xl border border-stone-200/90 bg-white p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-zinc-900">系统设置与月度定时调度</h1>
          <p className="text-xs text-zinc-500 mt-1">
            数据库动态配置（app_settings）覆盖 .env 默认值，每次 Run 自动固化配置快照；密钥与唯一审核人严格托管在 .env。
          </p>
        </div>

        <div className="rounded-xl border border-stone-200 bg-stone-50 px-4 py-2.5 text-xs space-y-1 shrink-0">
          <div className="flex items-center gap-2">
            <Clock className="w-3.5 h-3.5 text-teal-700" />
            <span className="font-semibold text-zinc-800">APScheduler 状态：</span>
            <span
              className={`font-semibold ${
                data.scheduler.running && data.scheduler.enabled
                  ? "text-emerald-700"
                  : "text-zinc-500"
              }`}
            >
              {data.scheduler.running
                ? data.scheduler.enabled
                  ? "运行中（已启用）"
                  : "运行中（定时已暂停）"
                : "未启动"}
            </span>
          </div>
          <div className="text-zinc-500 tabular-nums">
            下次触发：
            {data.scheduler.next_run_time
              ? formatDateTime(data.scheduler.next_run_time)
              : "未排期"}
          </div>
        </div>
      </div>

      {feedback ? (
        <div
          className={`rounded-xl px-4 py-3 text-xs flex items-center gap-2 border ${
            feedback.kind === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          {feedback.kind === "ok" ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0" />
          )}
          <span>{feedback.text}</span>
        </div>
      ) : null}

      {/* 1. Schedule Section */}
      <section className="rounded-2xl border border-stone-200/90 bg-white p-5 sm:p-6 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-zinc-900">1. 月度定时调度（schedule）</h2>
            <p className="text-xs text-zinc-500">
              标准 5 位 Cron（分 时 日 月 周），保存后立即热更新 APScheduler，无需重启服务。
            </p>
          </div>
          <span className="font-mono text-xs text-zinc-400">v{data.versions.schedule ?? 0}</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
          <label className="flex items-center gap-2.5 text-sm font-medium text-zinc-800 py-2">
            <input
              type="checkbox"
              checked={schedule.enabled}
              onChange={(e) => setSchedule({ ...schedule, enabled: e.target.checked })}
              className="w-4 h-4 accent-teal-700"
            />
            启用每月自动生成五情月报
          </label>

          <div className="space-y-1">
            <label className="block text-xs font-semibold text-zinc-700">Cron 表达式</label>
            <input
              type="text"
              value={schedule.cron}
              onChange={(e) => setSchedule({ ...schedule, cron: e.target.value })}
              className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
            />
          </div>

          <div className="space-y-1">
            <label className="block text-xs font-semibold text-zinc-700">时区（IANA）</label>
            <input
              type="text"
              value={schedule.timezone}
              onChange={(e) => setSchedule({ ...schedule, timezone: e.target.value })}
              className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="button"
            disabled={savingSection !== null}
            onClick={() => saveSection("schedule", schedule)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            {savingSection === "schedule" ? "保存中..." : "保存并热更新调度"}
          </button>
        </div>
      </section>

      {/* 2. Retrieval Section */}
      <section className="rounded-2xl border border-stone-200/90 bg-white p-5 sm:p-6 space-y-5">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-zinc-900">2. 五情信源、竞品与检索策略（retrieval）</h2>
            <p className="text-xs text-zinc-500">
              管理各视角权威域名白名单、全局垃圾站点黑名单、重点追踪竞品与巨潮直连开关（一行一个或逗号分隔）。
            </p>
          </div>
          <span className="font-mono text-xs text-zinc-400">v{data.versions.retrieval ?? 0}</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {Object.keys(PERSPECTIVE_LABELS).map((p) => (
            <div key={p} className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">
                {PERSPECTIVE_LABELS[p]} 权威域名
              </label>
              <textarea
                rows={4}
                value={listToLines(retrieval.perspectives[p]?.authoritative_domains || [])}
                onChange={(e) =>
                  setRetrieval({
                    ...retrieval,
                    perspectives: {
                      ...retrieval.perspectives,
                      [p]: { authoritative_domains: linesToList(e.target.value) },
                    },
                  })
                }
                className="w-full p-2.5 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
          ))}

          <div className="space-y-1">
            <label className="block text-xs font-semibold text-zinc-700">
              全局屏蔽黑名单（exclude_domains）
            </label>
            <textarea
              rows={4}
              value={listToLines(retrieval.exclude_domains)}
              onChange={(e) =>
                setRetrieval({ ...retrieval, exclude_domains: linesToList(e.target.value) })
              }
              className="w-full p-2.5 text-xs font-mono rounded-xl border border-stone-300"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1">
            <label className="block text-xs font-semibold text-zinc-700">
              重点追踪竞品清单（competitors）
            </label>
            <textarea
              rows={3}
              value={listToLines(retrieval.competitors)}
              onChange={(e) =>
                setRetrieval({ ...retrieval, competitors: linesToList(e.target.value) })
              }
              className="w-full p-2.5 text-xs rounded-xl border border-stone-300"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">单查询最大条数</label>
              <input
                type="number"
                min={1}
                max={20}
                value={retrieval.max_results_per_query}
                onChange={(e) =>
                  setRetrieval({
                    ...retrieval,
                    max_results_per_query: Number(e.target.value) || 6,
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">权威保底配额</label>
              <input
                type="number"
                min={0}
                max={10}
                value={retrieval.authoritative_quota}
                onChange={(e) =>
                  setRetrieval({
                    ...retrieval,
                    authoritative_quota: Number(e.target.value) || 0,
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">缺口补搜轮数 (0~2)</label>
              <input
                type="number"
                min={0}
                max={2}
                value={retrieval.max_reflection_rounds}
                onChange={(e) =>
                  setRetrieval({
                    ...retrieval,
                    max_reflection_rounds: Number(e.target.value) || 0,
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
            <label className="flex items-center gap-2 text-xs font-semibold text-zinc-700 pt-5">
              <input
                type="checkbox"
                checked={retrieval.cninfo_enabled}
                onChange={(e) => setRetrieval({ ...retrieval, cninfo_enabled: e.target.checked })}
                className="w-4 h-4 accent-teal-700"
              />
              启用巨潮公告直连
            </label>
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="button"
            disabled={savingSection !== null}
            onClick={() => saveSection("retrieval", retrieval)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            {savingSection === "retrieval" ? "保存中..." : "保存信源策略"}
          </button>
        </div>
      </section>

      {/* 3. LLM + Clarifier + Feishu Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* LLM */}
        <section className="rounded-2xl border border-stone-200/90 bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-zinc-900">3. 模型配置（llm）</h2>
            <span className="font-mono text-xs text-zinc-400">v{data.versions.llm ?? 0}</span>
          </div>
          <div className="space-y-3">
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">主推理模型</label>
              <input
                type="text"
                value={llm.text_model}
                onChange={(e) => setLlm({ ...llm, text_model: e.target.value })}
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">快速反思/Lint 模型</label>
              <input
                type="text"
                value={llm.fast_model}
                onChange={(e) => setLlm({ ...llm, fast_model: e.target.value })}
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">视觉模型</label>
              <input
                type="text"
                value={llm.vision_model}
                onChange={(e) => setLlm({ ...llm, vision_model: e.target.value })}
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-zinc-700">
                单视角看图上限 (0~5)
              </label>
              <input
                type="number"
                min={0}
                max={5}
                value={llm.vision_budget_per_perspective}
                onChange={(e) =>
                  setLlm({ ...llm, vision_budget_per_perspective: Number(e.target.value) || 0 })
                }
                className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
              />
            </div>
          </div>
          <button
            type="button"
            disabled={savingSection !== null}
            onClick={() => saveSection("llm", llm)}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            保存模型配置
          </button>
        </section>

        {/* Clarifier */}
        <section className="rounded-2xl border border-stone-200/90 bg-white p-5 space-y-4 flex flex-col justify-between">
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-zinc-900">4. ReAct 澄清器（clarifier）</h2>
              <span className="font-mono text-xs text-zinc-400">
                v{data.versions.clarifier ?? 0}
              </span>
            </div>
            <div className="space-y-3">
              <div className="space-y-1">
                <label className="block text-xs font-semibold text-zinc-700">
                  最大反问轮数 (1~3)
                </label>
                <input
                  type="number"
                  min={1}
                  max={3}
                  value={clarifier.max_rounds}
                  onChange={(e) =>
                    setClarifier({ ...clarifier, max_rounds: Number(e.target.value) || 1 })
                  }
                  className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
                />
              </div>
              <div className="space-y-1">
                <label className="block text-xs font-semibold text-zinc-700">
                  澄清会话 TTL（分钟，5~180）
                </label>
                <input
                  type="number"
                  min={5}
                  max={180}
                  value={clarifier.session_ttl_minutes}
                  onChange={(e) =>
                    setClarifier({
                      ...clarifier,
                      session_ttl_minutes: Number(e.target.value) || 30,
                    })
                  }
                  className="w-full px-3 py-2 text-xs font-mono rounded-xl border border-stone-300"
                />
              </div>
            </div>
          </div>
          <button
            type="button"
            disabled={savingSection !== null}
            onClick={() => saveSection("clarifier", clarifier)}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            保存澄清策略
          </button>
        </section>

        {/* Feishu Allowlist */}
        <section className="rounded-2xl border border-stone-200/90 bg-white p-5 space-y-4 flex flex-col justify-between">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-zinc-900">5. 飞书发起人白名单（feishu）</h2>
              <span className="font-mono text-xs text-zinc-400">v{data.versions.feishu ?? 0}</span>
            </div>
            <p className="text-xs text-zinc-500">
              允许通过飞书私聊或群 @机器人 发起专题调研的 open_id（一行一个）。审核人仅在 .env 配置。
            </p>
            <textarea
              rows={5}
              value={feishuOpenIdsText}
              onChange={(e) => setFeishuOpenIdsText(e.target.value)}
              placeholder="ou_xxxxxxxxxxxx"
              className="w-full p-2.5 text-xs font-mono rounded-xl border border-stone-300"
            />
          </div>
          <button
            type="button"
            disabled={savingSection !== null}
            onClick={() =>
              saveSection("feishu", { allowed_open_ids: linesToList(feishuOpenIdsText) })
            }
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            保存飞书白名单
          </button>
        </section>
      </div>

      {/* Read-only Secrets Status (.env only) */}
      <section className="rounded-2xl border border-stone-200/90 bg-stone-50/90 p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-bold text-zinc-800">
          <KeyRound className="w-4 h-4 text-teal-700" />
          只读凭证与根权限状态（仅托管在 .env，严禁网页修改或明文展示）
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {Object.entries(data.secrets_status).map(([key, configured]) => (
            <div
              key={key}
              className="rounded-xl bg-white border border-stone-200 px-3.5 py-2.5 flex items-center justify-between text-xs"
            >
              <span className="font-mono text-zinc-700">{SECRET_LABELS[key] || key}</span>
              <span
                className={`inline-flex items-center gap-1 font-semibold px-2 py-0.5 rounded-full ${
                  configured
                    ? "bg-emerald-50 text-emerald-800"
                    : "bg-stone-100 text-stone-500"
                }`}
              >
                <ShieldCheck className="w-3 h-3" />
                {configured ? "已配置" : "未配置"}
              </span>
            </div>
          ))}
        </div>
        <div className="text-[11px] text-zinc-500 flex items-center gap-4 flex-wrap pt-1 font-mono">
          <span>PUBLIC_BASE_URL={data.readonly_env.public_base_url}</span>
          <span>DEEPSEEK_BASE_URL={data.readonly_env.deepseek_base_url}</span>
        </div>
      </section>
    </div>
  );
}
