import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const SESSION_COOKIE_NAME = "jiumai_admin_token";

function hasPlausibleToken(raw: string | undefined): boolean {
  if (!raw) return false;
  const parts = raw.split(".");
  return parts.length === 2 && parts[0].length > 10 && parts[1].length > 16;
}

export function middleware(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const token = request.cookies.get(SESSION_COOKIE_NAME)?.value;

  if (hasPlausibleToken(token)) {
    return NextResponse.next();
  }

  if (pathname.startsWith("/api/admin/")) {
    return NextResponse.json({ detail: "Authentication required." }, { status: 401 });
  }

  const loginUrl = new URL("/login", request.url);
  loginUrl.searchParams.set("next", `${pathname}${search}`);
  return NextResponse.redirect(loginUrl);
}

export const config = {
  matcher: ["/review/:path*", "/admin/:path*", "/api/admin/:path*"],
};
