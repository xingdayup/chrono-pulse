"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { BrandMark } from "@/components/BrandMark";

export function SiteHeader() {
  const pathname = usePathname();
  const isHome = pathname === "/" || pathname.startsWith("/reports");
  const isTimeline = pathname.startsWith("/timeline");
  const isAdmin =
    pathname.startsWith("/admin") || pathname.startsWith("/review") || pathname === "/login";

  const navLink = (href: string, label: string, active: boolean) => (
    <Link
      href={href}
      className={`relative py-5 text-sm transition-colors ${
        active
          ? "text-[#121715] font-semibold"
          : "text-[#58645e] hover:text-[#121715] font-normal"
      }`}
    >
      {label}
      {active ? (
        <span className="absolute left-0 right-0 bottom-0 h-[2px] bg-[#F37021]" />
      ) : null}
    </Link>
  );

  return (
    <header className="sticky top-0 z-40 bg-white/92 backdrop-blur-md border-b border-[#e4e6e2]">
      <div className="max-w-6xl mx-auto px-5 sm:px-8 h-16 flex items-center justify-between gap-6">
        <Link href="/" className="flex items-center gap-3 group">
          <BrandMark className="w-8 h-8 shrink-0" />
          <div className="flex items-baseline gap-2.5">
            <span className="font-serif-display text-lg font-bold tracking-tight text-[#121715]">
              九脉
            </span>
            <span className="hidden sm:inline text-xs text-[#58645e] border-l border-[#d8dcd7] pl-2.5">
              华润三九健康 AI 情报站
            </span>
          </div>
        </Link>

        <nav className="flex items-center gap-6 sm:gap-8">
          {navLink("/", "月刊与专题", isHome)}
          {navLink("/timeline", "纵向演进", isTimeline)}
          {navLink("/admin/runs", "审校后台", isAdmin)}
        </nav>
      </div>
    </header>
  );
}
