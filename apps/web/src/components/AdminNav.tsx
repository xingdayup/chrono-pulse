"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

export function AdminNav({ extraLabel }: { extraLabel?: string }) {
  const pathname = usePathname();
  const router = useRouter();

  async function handleLogout() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.push("/login");
    router.refresh();
  }

  return (
    <div className="border-b border-[#e4e6e2] bg-[#fafaf8]">
      <div className="max-w-7xl mx-auto px-5 sm:px-8 h-12 flex items-center justify-between gap-4">
        <div className="flex items-center gap-6 text-xs">
          <Link
            href="/admin/runs"
            className={`py-3.5 border-b-2 transition-colors ${
              pathname.startsWith("/admin/runs")
                ? "border-[#006b46] text-[#121715] font-semibold"
                : "border-transparent text-[#58645e] hover:text-[#121715]"
            }`}
          >
            任务与断点续跑
          </Link>
          <Link
            href="/admin/conflicts"
            className={`py-3.5 border-b-2 transition-colors ${
              pathname.startsWith("/admin/conflicts")
                ? "border-[#006b46] text-[#121715] font-semibold"
                : "border-transparent text-[#58645e] hover:text-[#121715]"
            }`}
          >
            台账冲突裁决
          </Link>
          <Link
            href="/admin/settings"
            className={`py-3.5 border-b-2 transition-colors ${
              pathname.startsWith("/admin/settings")
                ? "border-[#006b46] text-[#121715] font-semibold"
                : "border-transparent text-[#58645e] hover:text-[#121715]"
            }`}
          >
            系统设置与定时调度
          </Link>
          {extraLabel ? <span className="text-[#d6570c] font-medium">{extraLabel}</span> : null}
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="text-xs text-[#58645e] hover:text-[#121715] cursor-pointer transition-colors"
        >
          退出登录
        </button>
      </div>
    </div>
  );
}
