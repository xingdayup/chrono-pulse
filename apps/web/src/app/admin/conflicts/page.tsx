import { redirect } from "next/navigation";

import { AdminNav } from "@/components/AdminNav";
import { ConflictsConsole } from "@/components/ConflictsConsole";
import { ApiError, fetchAdminConflicts } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function AdminConflictsPage() {
  let conflicts;
  try {
    conflicts = await fetchAdminConflicts();
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      redirect("/login?next=/admin/conflicts");
    }
    throw err;
  }

  return (
    <div>
      <AdminNav />
      <ConflictsConsole initialConflicts={conflicts} />
    </div>
  );
}
