import { NextResponse } from "next/server";

import { clearAdminTokenCookie } from "@/lib/session";

export async function POST(request: Request) {
  await clearAdminTokenCookie(request);
  return NextResponse.json({ ok: true });
}
