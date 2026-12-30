import { BrandMark } from "@/components/BrandMark";
import { LoginForm } from "@/components/LoginForm";

export const dynamic = "force-dynamic";

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string }>;
}) {
  const { next } = await searchParams;

  return (
    <div className="max-w-md mx-auto px-5 py-20 sm:py-28">
      <div className="border border-[#e4e6e2] rounded-[12px] bg-white p-8 sm:p-10 space-y-8">
        <div className="space-y-3">
          <BrandMark className="w-9 h-9" />
          <h1 className="font-serif-display text-2xl font-bold text-[#121715]">
            进入审校与运维后台
          </h1>
          <p className="text-xs text-[#58645e] leading-relaxed">
            仅限审校人员访问，会话采用 HttpOnly 签名 Cookie 保护。
          </p>
        </div>

        <LoginForm nextPath={next || "/admin/runs"} />
      </div>
    </div>
  );
}
