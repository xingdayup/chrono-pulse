import { ShieldCheck } from "lucide-react";

import { LoginForm } from "@/components/LoginForm";

export const dynamic = "force-dynamic";

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string }>;
}) {
  const { next } = await searchParams;

  return (
    <div className="max-w-md mx-auto px-4 py-16 sm:py-24">
      <div className="rounded-3xl border border-stone-200/90 bg-white p-7 sm:p-8 shadow-xs space-y-6">
        <div className="space-y-2 text-center">
          <div className="w-11 h-11 rounded-2xl bg-teal-50 border border-teal-200 text-teal-700 flex items-center justify-center mx-auto">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <h1 className="text-xl font-bold text-zinc-900">九脉管理后台登录</h1>
          <p className="text-xs text-zinc-500 leading-relaxed">
            仅限审校与运维人员进入。会话采用 HttpOnly 签名 Cookie 保护，浏览器端不接触原始密钥。
          </p>
        </div>

        <LoginForm nextPath={next || "/admin/runs"} />
      </div>
    </div>
  );
}
