import { NextRequest, NextResponse } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { clearAdminTokenCookie, getAdminToken } from "@/lib/session";

const ALLOWED_PATTERNS: RegExp[] = [
  /^auth\/me$/,
  /^runs$/,
  /^runs\/monthly$/,
  /^runs\/\d+$/,
  /^runs\/\d+\/resume$/,
  /^reports\/\d+$/,
  /^reports\/\d+\/draft$/,
  /^reports\/\d+\/publish$/,
  /^reports\/\d+\/reject$/,
  /^reports\/\d+\/wiki-sync$/,
  /^settings$/,
  /^settings\/[a-z_]+$/,
  /^conflicts$/,
  /^conflicts\/\d+\/resolve$/,
];

async function proxyAdmin(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const token = await getAdminToken();
  if (!token) {
    return NextResponse.json({ detail: "Authentication required." }, { status: 401 });
  }

  const { path } = await context.params;
  const joined = path.join("/");
  if (!ALLOWED_PATTERNS.some((re) => re.test(joined))) {
    return NextResponse.json({ detail: "Admin endpoint not found." }, { status: 404 });
  }

  const search = request.nextUrl.search || "";
  const url = `${API_BASE_URL}/api/admin/${joined}${search}`;
  const method = request.method;
  const hasBody = method !== "GET" && method !== "HEAD";
  const bodyText = hasBody ? await request.text() : undefined;

  const upstream = await fetch(url, {
    method,
    headers: {
      Accept: "application/json",
      ...(hasBody ? { "Content-Type": "application/json" } : {}),
      Authorization: `Bearer ${token}`,
    },
    body: bodyText || undefined,
    cache: "no-store",
  });

  if (upstream.status === 401) {
    await clearAdminTokenCookie();
  }

  const payload = await upstream.json().catch(() => ({ detail: upstream.statusText }));
  return NextResponse.json(payload, { status: upstream.status });
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyAdmin(request, context);
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyAdmin(request, context);
}

export async function PUT(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyAdmin(request, context);
}
