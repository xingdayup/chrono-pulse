"use client";

import { useEffect, useState } from "react";

export interface TocHeading {
  id: string;
  text: string;
}

export function ReportToc({
  headings,
  sourcesCount,
}: {
  headings: TocHeading[];
  sourcesCount: number;
}) {
  const [activeId, setActiveId] = useState<string>(headings[0]?.id || "");

  useEffect(() => {
    const ids = [...headings.map((h) => h.id), "sources-section"];
    const elements = ids
      .map((id) => document.getElementById(id))
      .filter((el): el is HTMLElement => Boolean(el));
    if (elements.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]?.target.id) {
          setActiveId(visible[0].target.id);
        }
      },
      { rootMargin: "-96px 0px -65% 0px", threshold: 0.05 }
    );

    for (const el of elements) observer.observe(el);
    return () => observer.disconnect();
  }, [headings]);

  return (
    <div className="space-y-3">
      <div className="text-xs font-semibold text-[#121715] pb-2 border-b border-[#e4e6e2]">
        目录
      </div>
      <nav className="space-y-1 border-l border-[#e4e6e2]">
        {headings.map((h) => {
          const isActive = activeId === h.id;
          return (
            <a
              key={h.id}
              href={`#${h.id}`}
              className={`block pl-3.5 py-1.5 -ml-px text-xs leading-relaxed transition-colors border-l-2 ${
                isActive
                  ? "border-[#F37021] text-[#121715] font-semibold"
                  : "border-transparent text-[#6d7973] hover:text-[#121715]"
              }`}
            >
              {h.text}
            </a>
          );
        })}
        {sourcesCount > 0 ? (
          <a
            href="#sources-section"
            className={`block pl-3.5 py-1.5 -ml-px text-xs leading-relaxed transition-colors border-l-2 ${
              activeId === "sources-section"
                ? "border-[#F37021] text-[#121715] font-semibold"
                : "border-transparent text-[#6d7973] hover:text-[#121715]"
            }`}
          >
            公开参考来源（{sourcesCount}）
          </a>
        ) : null}
      </nav>
    </div>
  );
}
