import { cookies } from "next/headers";

export const SESSION_COOKIE_NAME = "jiumai_admin_token";

function shouldUseSecureCookie(request?: Request): boolean {
  if (process.env.COOKIE_SECURE === "true") return true;
  if (process.env.COOKIE_SECURE === "false") return false;
  const proto = request?.headers.get("x-forwarded-proto");
  if (proto) return proto.split(",")[0].trim() === "https";
  if (request?.url) return request.url.startsWith("https://");
  return (process.env.PUBLIC_BASE_URL || "").startsWith("https://");
}

export async function getAdminToken(): Promise<string | null> {
  const cookieStore = await cookies();
  return cookieStore.get(SESSION_COOKIE_NAME)?.value ?? null;
}

export async function setAdminTokenCookie(
  token: string,
  expiresAtIso: string,
  request?: Request
): Promise<void> {
  const cookieStore = await cookies();
  const expires = new Date(expiresAtIso);
  cookieStore.set(SESSION_COOKIE_NAME, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: shouldUseSecureCookie(request),
    path: "/",
    expires: Number.isNaN(expires.getTime()) ? undefined : expires,
  });
}

export async function clearAdminTokenCookie(request?: Request): Promise<void> {
  const cookieStore = await cookies();
  cookieStore.set(SESSION_COOKIE_NAME, "", {
    httpOnly: true,
    sameSite: "lax",
    secure: shouldUseSecureCookie(request),
    path: "/",
    maxAge: 0,
  });
}
