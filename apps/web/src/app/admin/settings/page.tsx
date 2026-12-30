import { redirect } from "next/navigation";

import { AdminNav } from "@/components/AdminNav";
import { SettingsConsole } from "@/components/SettingsConsole";
import { ApiError, fetchAdminSettings } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function AdminSettingsPage() {
  let settingsData;
  try {
    settingsData = await fetchAdminSettings();
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      redirect("/login?next=/admin/settings");
    }
    throw err;
  }

  return (
    <div>
      <AdminNav />
      <SettingsConsole initialData={settingsData} />
    </div>
  );
}
