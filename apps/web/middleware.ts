import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

export function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;

  // ── Platform admin section (separate identity plane) ──────────────────────
  if (pathname.startsWith("/platform-admin")) {
    if (
      pathname === "/platform-admin/login" ||
      pathname.startsWith("/platform-admin/set-password") ||
      pathname.startsWith("/platform-admin/forgot-password")
    )
      return NextResponse.next();

    const platformToken = req.cookies.get("platform_token");
    if (!platformToken) {
      const loginUrl = req.nextUrl.clone();
      loginUrl.pathname = "/platform-admin/login";
      return NextResponse.redirect(loginUrl);
    }
    return NextResponse.next();
  }

  // ── Customer-facing app ───────────────────────────────────────────────────
  if (
    pathname.startsWith("/login") ||
    pathname.startsWith("/register") ||
    pathname.startsWith("/invite") ||
    pathname.startsWith("/set-password") ||
    pathname.startsWith("/forgot-password")
  ) return NextResponse.next();

  const token = req.cookies.get("token");
  if (!token) {
    const loginUrl = req.nextUrl.clone();
    loginUrl.pathname = "/login";
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  // Run on all routes except Next.js internals, static files, and Next.js API routes
  matcher: ["/((?!_next/static|_next/image|favicon.ico|api/).*)"],
};
