"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, BookOpen, GitBranch, ShieldCheck } from "lucide-react";

export function SiteHeader() {
  const pathname = usePathname();
  const isAdmin = pathname.startsWith("/admin") || pathname.startsWith("/review");

  const navItem = (href: string, label: string, active: boolean, icon: React.ReactNode) => (
    <Link
      href={href}
      className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
        active
          ? "bg-teal-50 text-teal-800 border border-teal-200/70"
          : "text-zinc-600 hover:text-zinc-900 hover:bg-stone-100"
      }`}
    >
      {icon}
      <span>{label}</span>
    </Link>
  );

  return (
    <header className="sticky top-0 z-30 border-b border-stone-200/80 bg-white/90 backdrop-blur-md">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 h-15 flex items-center justify-between gap-4">
        <Link href="/" className="flex items-center gap-2.5 group">
          <div className="w-8 h-8 rounded-lg bg-teal-700 text-white flex items-center justify-center shadow-xs group-hover:bg-teal-800 transition-colors">
            <Activity className="w-4 h-4" />
          </div>
          <div className="leading-tight">
            <div className="flex items-baseline gap-1.5">
              <span className="font-bold text-base tracking-tight text-zinc-900">九脉</span>
              <span className="text-[11px] font-semibold tracking-wider uppercase text-teal-700">
                JiuMai
              </span>
            </div>
            <p className="text-[11px] text-zinc-500 hidden sm:block">
              健康 AI 五情公开情报站 · 华润三九视角
            </p>
          </div>
        </Link>

        <nav className="flex items-center gap-1 sm:gap-2">
          {navItem(
            "/",
            "情报首页",
            pathname === "/" || pathname.startsWith("/reports"),
            <BookOpen className="w-3.5 h-3.5" />
          )}
          {navItem(
            "/timeline",
            "纵向演进",
            pathname.startsWith("/timeline"),
            <GitBranch className="w-3.5 h-3.5" />
          )}
          <div className="w-px h-4 bg-stone-200 mx-1 hidden sm:block" />
          {navItem(
            "/admin/runs",
            isAdmin ? "管理后台" : "审校与管理",
            isAdmin || pathname === "/login",
            <ShieldCheck className="w-3.5 h-3.5" />
          )}
        </nav>
      </div>
    </header>
  );
}
