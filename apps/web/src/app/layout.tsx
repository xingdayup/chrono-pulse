import type { Metadata } from "next";
import "./globals.css";

import { BrandMark } from "@/components/BrandMark";
import { SiteHeader } from "@/components/SiteHeader";

const GOOGLE_FONTS_HREF =
  "https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600;700&family=Noto+Sans+SC:wght@400;500;600;700&family=Noto+Serif+SC:wght@500;600;700&display=swap";

export const metadata: Metadata = {
  title: "九脉 · 华润三九视角健康 AI 五情情报站",
  description:
    "面向华润三九视角的健康 AI 行业五情情报与纵向演进台账，所有内容均基于公开权威披露并经人工终审。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link rel="stylesheet" href={GOOGLE_FONTS_HREF} />
      </head>
      <body className="min-h-screen flex flex-col bg-white text-[#121715] selection:bg-[#F37021]/18 selection:text-[#121715]">
        <SiteHeader />
        <main className="flex-1 w-full">{children}</main>
        <footer className="border-t border-[#e4e6e2] bg-[#f6f6f3] mt-24">
          <div className="max-w-6xl mx-auto px-5 sm:px-8 py-10 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-6">
            <div className="flex items-center gap-3.5">
              <BrandMark className="w-7 h-7 shrink-0" />
              <div className="space-y-0.5">
                <div className="font-serif-display text-sm font-semibold text-[#121715]">
                  九脉情报站
                </div>
                <p className="text-xs text-[#58645e]">
                  华润三九公开信息对标视角下的健康 AI 行业五情观察
                </p>
              </div>
            </div>
            <p className="text-xs text-[#58645e] max-w-md sm:text-right leading-relaxed">
              本站全部公开报告均取材自监管部门公告、上市公司公开披露及权威行业研究，经人工核验后刊发。
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
