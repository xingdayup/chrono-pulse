import Link from "next/link";
import { ArrowLeft, FileX2 } from "lucide-react";

export default function NotFound() {
  return (
    <div className="max-w-lg mx-auto px-4 py-24 text-center space-y-4">
      <div className="w-12 h-12 rounded-2xl bg-stone-100 border border-stone-200 text-zinc-500 flex items-center justify-center mx-auto">
        <FileX2 className="w-6 h-6" />
      </div>
      <h1 className="text-xl font-bold text-zinc-900">未找到对应公开页面或报告</h1>
      <p className="text-sm text-zinc-500">
        该报告可能尚未发布、路径有误，或仅限审校后台查看。
      </p>
      <div className="pt-2">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#F37021] to-[#DD5D10] hover:from-[#FF7D2E] hover:to-[#F37021] text-white text-sm font-semibold"
        >
          <ArrowLeft className="w-4 h-4" />
          返回情报首页
        </Link>
      </div>
    </div>
  );
}
