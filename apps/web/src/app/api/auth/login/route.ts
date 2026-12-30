import { NextResponse } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { setAdminTokenCookie } from "@/lib/session";

export async function POST(request: Request) {
  let body: { password?: string };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid JSON body." }, { status: 400 });
  }

  const resp = await fetch(`${API_BASE_URL}/api/admin/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ password: body.password ?? "" }),
    cache: "no-store",
  });

  const data = await resp.json().catch(() => ({ detail: resp.statusText }));
  if (!resp.ok) {
    return NextResponse.json(data, { status: resp.status });
  }

  await setAdminTokenCookie(data.token, data.expires_at, request);
  return NextResponse.json({ ok: true, expires_at: data.expires_at });
}
