import { NextResponse } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { getAdminToken } from "@/lib/session";

const SHA256_RE = /^[0-9a-f]{64}$/;

export async function GET(
  _request: Request,
  context: { params: Promise<{ sha: string }> }
) {
  const token = await getAdminToken();
  if (!token) {
    return NextResponse.json({ detail: "Authentication required." }, { status: 401 });
  }

  const { sha } = await context.params;
  const normalized = sha.trim().toLowerCase();
  if (!SHA256_RE.test(normalized)) {
    return NextResponse.json({ detail: "Artifact not found." }, { status: 404 });
  }

  const upstream = await fetch(`${API_BASE_URL}/api/admin/artifacts/${normalized}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  if (!upstream.ok) {
    const err = await upstream.json().catch(() => ({ detail: upstream.statusText }));
    return NextResponse.json(err, { status: upstream.status });
  }

  const buffer = await upstream.arrayBuffer();
  return new NextResponse(buffer, {
    status: 200,
    headers: {
      "Content-Type": upstream.headers.get("content-type") || "application/octet-stream",
      "Cache-Control": upstream.headers.get("cache-control") || "private, max-age=3600",
      "Content-Disposition": upstream.headers.get("content-disposition") || "inline",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
