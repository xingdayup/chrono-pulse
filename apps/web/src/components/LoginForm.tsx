"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldAlert } from "lucide-react";

export function LoginForm({ nextPath }: { nextPath: string }) {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!password.trim()) return;
    setSubmitting(true);
    setError(null);

    try {
      const resp = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setError(data.detail || "口令错误或登录受限");
        return;
      }
      const safeTarget =
        nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/admin/runs";
      router.push(safeTarget);
      router.refresh();
    } catch {
      setError("无法连接认证服务，请确认后端已启动。");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-5">
      <div className="space-y-2">
        <label htmlFor="admin-password" className="block text-xs font-medium text-[#121715]">
          管理员口令
        </label>
        <input
          id="admin-password"
          type="password"
          autoFocus
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="请输入 .env 中的 ADMIN_PASSWORD"
          className="w-full px-3.5 py-2.5 text-sm rounded-[8px] border border-[#d8dcd7] bg-[#fafaf8] focus:bg-white focus:outline-none focus:border-[#121715]"
        />
      </div>

      {error ? (
        <div className="border-l-2 border-rose-600 bg-rose-50 px-3 py-2 text-xs text-rose-800 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      ) : null}

      <button
        type="submit"
        disabled={submitting}
        className="w-full bg-[#F37021] hover:bg-[#d6570c] disabled:opacity-60 text-white text-sm font-medium py-2.5 rounded-[8px] transition-colors cursor-pointer"
      >
        {submitting ? "验证中..." : "登录后台"}
      </button>
    </form>
  );
}
