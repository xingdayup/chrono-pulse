import type { Metadata } from "next";
import { Cormorant_Garamond, Noto_Sans_SC, Noto_Serif_SC } from "next/font/google";
import "./globals.css";

import { BrandMark } from "@/components/BrandMark";
import { SiteHeader } from "@/components/SiteHeader";

const notoSans = Noto_Sans_SC({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-sans-sc",
  display: "swap",
});

const notoSerif = Noto_Serif_SC({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-serif-sc",
  display: "swap",
});

const cormorant = Cormorant_Garamond({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-cormorant",
  display: "swap",
});

export const metadata: Metadata = {
  title: "九脉 · 华润三九视角健康 AI 五情情报站",
  description:
    "面向华润三九视角的健康 AI 行业五情情报与纵向演进台账，所有内容均基于公开权威披露并经人工终审。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="zh-CN"
      className={`${notoSans.variable} ${notoSerif.variable} ${cormorant.variable}`}
    >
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
