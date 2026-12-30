import { redirect } from "next/navigation";

import { AdminNav } from "@/components/AdminNav";
import { RunsConsole } from "@/components/RunsConsole";
import { ApiError, fetchAdminRuns } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function AdminRunsPage() {
  let runs;
  try {
    runs = await fetchAdminRuns();
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      redirect("/login?next=/admin/runs");
    }
    throw err;
  }

  return (
    <div>
      <AdminNav />
      <RunsConsole initialRuns={runs} />
    </div>
  );
}
