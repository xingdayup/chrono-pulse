import type { Metadata } from "next";
import "./globals.css";

import { SiteHeader } from "@/components/SiteHeader";

export const metadata: Metadata = {
  title: "九脉 JiuMai · 健康 AI 五情公开情报站",
  description:
    "面向华润三九视角的健康 AI 行业自动化五情情报站：月度五情报告、会议与事件专题、纵向时序演进台账。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen flex flex-col bg-[#f8f7f4] text-zinc-900">
        <SiteHeader />
        <main className="flex-1 w-full">{children}</main>
        <footer className="border-t border-stone-200/80 bg-white/70 mt-16">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 text-xs text-zinc-500">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-zinc-700">九脉 JiuMai</span>
              <span>·</span>
              <span>健康 AI 五情自动化情报站（华润三九公开信息对标视角）</span>
            </div>
            <div>全部公开内容均基于权威公开披露与可追溯来源，经人工审校后发布</div>
          </div>
        </footer>
      </body>
    </html>
  );
}
