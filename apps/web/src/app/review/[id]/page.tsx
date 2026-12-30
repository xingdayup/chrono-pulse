import { notFound, redirect } from "next/navigation";

import { AdminNav } from "@/components/AdminNav";
import { ReviewWorkbench } from "@/components/ReviewWorkbench";
import { ApiError, fetchAdminReport } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function ReviewPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const reportId = Number.parseInt(id, 10);
  if (!Number.isFinite(reportId) || reportId <= 0) {
    notFound();
  }

  let report;
  try {
    report = await fetchAdminReport(reportId);
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      redirect(`/login?next=/review/${reportId}`);
    }
    if (err instanceof ApiError && err.status === 404) {
      notFound();
    }
    throw err;
  }

  return (
    <div>
      <AdminNav extraLabel={`审校工作台 · Report #${report.id}`} />
      <ReviewWorkbench initialReport={report} />
    </div>
  );
}
