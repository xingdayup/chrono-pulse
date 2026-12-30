import Link from "next/link";
import { notFound } from "next/navigation";
import { AlertTriangle, ArrowLeft, ArrowUpRight, ExternalLink } from "lucide-react";

import { MarkdownView } from "@/components/MarkdownView";
import { ReportToc, type TocHeading } from "@/components/ReportToc";
import { fetchPublicReport } from "@/lib/api";
import { ENTITY_KIND_META, formatDateTime, slugifyHeading } from "@/lib/format";

export const dynamic = "force-dynamic";

const CONFLICT_TYPE_LABELS: Record<string, string> = {
  POLICY_UPDATE: "政策演进",
  METRIC_CHANGE: "指标更新",
  CONTRADICTION: "口径冲突",
};

function extractH2Headings(
  markdown: string,
  opts: { hasSourcesSection: boolean }
): TocHeading[] {
  const out: TocHeading[] = [];
  const seen = new Set<string>();
  for (const line of markdown.split(/\r?\n/)) {
    const m = /^##\s+(.+?)\s*$/.exec(line);
    if (!m) continue;
    const text = m[1].replace(/[*_`]/g, "").trim();
    if (opts.hasSourcesSection && text === "可追溯参考来源") continue;
    const id = slugifyHeading(text);
    if (!id || seen.has(id)) continue;
    seen.add(id);
    out.push({ id, text });
  }
  return out;
}

export default async function PublicReportPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const report = await fetchPublicReport(slug);
  if (!report) {
    notFound();
  }

  const headings = extractH2Headings(report.markdown, {
    hasSourcesSection: report.sources.length > 0,
  });
  const isMonthly = report.run_type === "MONTHLY";

  return (
    <div className="bg-white">
      {/* Sunlit Editorial Article Masthead */}
      <header className="border-b border-[#e4e6e2] bg-[#fafaf8]">
        <div className="max-w-6xl mx-auto px-5 sm:px-8 py-10 sm:py-14 space-y-6">
          <div className="flex items-center justify-between gap-4 text-xs text-[#58645e]">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 hover:text-[#121715] transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              返回月刊首页
            </Link>
            <Link
              href="/timeline"
              className="inline-flex items-center gap-1 text-[#006b46] hover:text-[#F37021] font-medium transition-colors"
            >
              查看纵向台账
              <ArrowUpRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="max-w-4xl space-y-4">
            <div className="flex items-center gap-3 flex-wrap text-xs text-[#58645e]">
              <span className="inline-flex items-center gap-1.5 font-medium text-[#121715]">
                <span
                  className={`w-2 h-2 rounded-full ${
                    isMonthly ? "bg-[#006b46]" : "bg-[#F37021]"
                  }`}
                />
                {isMonthly ? "月度五情报告" : "会议与事件专题"}
              </span>
              <span className="text-[#c5cbc7]">/</span>
              <span className="tabular-nums">第 {report.published_version} 版</span>
              <span className="text-[#c5cbc7]">/</span>
              <span className="tabular-nums">
                窗口 {report.window_start} 至 {report.window_end}
              </span>
              <span className="text-[#c5cbc7]">/</span>
              <span className="tabular-nums">刊发于 {formatDateTime(report.published_at)}</span>
            </div>

            <h1 className="font-serif-display text-3xl sm:text-[40px] font-bold text-[#121715] leading-[1.24] tracking-tight">
              {report.title}
            </h1>

            {report.summary ? (
              <p className="text-base text-[#49554f] leading-[1.88] max-w-[66ch] pt-1">
                {report.summary}
              </p>
            ) : null}
          </div>
        </div>
      </header>

      {/* Two-Column Calm Reader */}
      <div className="max-w-6xl mx-auto px-5 sm:px-8 py-12 sm:py-16 grid grid-cols-1 lg:grid-cols-12 gap-12 items-start">
        {/* Main Editorial Prose (8 cols, ~68ch optimal reading measure) */}
        <div className="lg:col-span-8 space-y-10 min-w-0">
          {/* Cross-Month Changes & Conflicts Notice */}
          {report.changes.length > 0 ? (
            <section className="bg-[#f6f6f3] border-l-[3px] border-[#F37021] px-5 py-5 space-y-3">
              <div className="text-sm font-semibold text-[#121715]">
                本期跨月演进与口径变化（{report.changes.length}）
              </div>
              <div className="divide-y divide-[#e4e6e2]">
                {report.changes.map((chg, idx) => {
                  const label = CONFLICT_TYPE_LABELS[chg.conflict_type] || chg.conflict_type;
                  const kindMeta = ENTITY_KIND_META[chg.entity_kind];
                  return (
                    <div
                      key={idx}
                      className="py-3 first:pt-1 last:pb-0 flex flex-col sm:flex-row sm:items-baseline justify-between gap-2"
                    >
                      <div className="space-y-1">
                        <div className="text-sm">
                          <span className="font-semibold text-[#d6570c] mr-2">{label}</span>
                          <span className="font-semibold text-[#121715]">{chg.entity_name}</span>
                          {kindMeta ? (
                            <span className="text-xs text-[#6d7973] ml-2">{kindMeta.label}</span>
                          ) : null}
                        </div>
                        <p className="text-xs text-[#49554f] leading-relaxed">{chg.summary}</p>
                      </div>
                      {!chg.resolved ? (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-700 shrink-0">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          待持续核实
                        </span>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}

          <article>
            <MarkdownView content={report.markdown} />
          </article>

          {/* Traceable Public Sources */}
          {report.sources.length > 0 ? (
            <section
              id="sources-section"
              className="pt-10 border-t border-[#121715] space-y-5 scroll-mt-24"
            >
              <div className="flex items-baseline justify-between gap-4">
                <h2 className="font-serif-display text-xl font-bold text-[#121715]">
                  可追溯公开参考来源（{report.sources.length}）
                </h2>
                <span className="text-xs text-[#6d7973]">全部取自公网权威与公开披露</span>
              </div>
              <ol className="divide-y divide-[#e4e6e2] text-sm">
                {report.sources.map((src, index) => (
                  <li key={src.url} className="py-3.5 flex items-baseline gap-4">
                    <span className="font-numeral text-base font-semibold text-[#006b46] w-7 shrink-0">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <div className="min-w-0 flex-1 space-y-1">
                      <a
                        href={src.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-medium text-[#121715] hover:text-[#F37021] inline-flex items-center gap-1.5 break-words transition-colors"
                      >
                        <span>{src.title}</span>
                        <ExternalLink className="w-3.5 h-3.5 shrink-0 text-[#8a948e]" />
                      </a>
                      <div className="text-xs text-[#6d7973] flex items-center gap-3 flex-wrap">
                        {src.publisher ? <span>{src.publisher}</span> : null}
                        {src.published_at ? (
                          <span className="tabular-nums">{src.published_at}</span>
                        ) : src.date_unknown ? (
                          <span className="text-[#d6570c]">原文未标注日期</span>
                        ) : null}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          ) : null}
        </div>

        {/* Quiet Frameless Sticky Right Rail */}
        <aside className="lg:col-span-4 lg:pl-6 space-y-8 lg:sticky lg:top-24">
          {headings.length > 0 ? (
            <ReportToc headings={headings} sourcesCount={report.sources.length} />
          ) : null}

          <div className="pt-6 border-t border-[#e4e6e2] space-y-2.5 text-xs text-[#58645e] leading-relaxed">
            <div className="font-semibold text-[#121715]">公开信息合规说明</div>
            <p>
              本报告中「我情」分析仅基于华润三九（000999.SZ）公开披露的巨潮公告、投资者关系记录与权威财经报道，不含任何未公开内部数据。
            </p>
            <Link
              href="/timeline?kind=SELF_BENCHMARK"
              className="inline-flex items-center gap-1 font-medium text-[#006b46] hover:text-[#F37021] pt-1 transition-colors"
            >
              查看华润三九纵向对标档案
              <ArrowUpRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}
