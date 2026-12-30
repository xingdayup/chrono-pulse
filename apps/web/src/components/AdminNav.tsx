"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ListChecks, LogOut, Settings } from "lucide-react";

export function AdminNav({ extraLabel }: { extraLabel?: string }) {
  const pathname = usePathname();
  const router = useRouter();

  async function handleLogout() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.push("/login");
    router.refresh();
  }

  return (
    <div className="border-b border-stone-200 bg-white">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-12 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <Link
            href="/admin/runs"
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors ${
              pathname.startsWith("/admin/runs")
                ? "bg-zinc-900 text-white"
                : "text-zinc-600 hover:bg-stone-100"
            }`}
          >
            <ListChecks className="w-3.5 h-3.5" />
            任务与断点续跑
          </Link>
          <Link
            href="/admin/settings"
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors ${
              pathname.startsWith("/admin/settings")
                ? "bg-zinc-900 text-white"
                : "text-zinc-600 hover:bg-stone-100"
            }`}
          >
            <Settings className="w-3.5 h-3.5" />
            系统设置与定时调度
          </Link>
          {extraLabel ? (
            <span className="text-xs text-teal-800 bg-teal-50 border border-teal-200 px-2.5 py-1 rounded-md font-medium">
              {extraLabel}
            </span>
          ) : null}
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="inline-flex items-center gap-1.5 text-xs text-zinc-500 hover:text-zinc-900 px-2.5 py-1 rounded-md hover:bg-stone-100 transition-colors cursor-pointer"
        >
          <LogOut className="w-3.5 h-3.5" />
          退出登录
        </button>
      </div>
    </div>
  );
}
