import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API_BASE = (process.env.API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

/** Proxy an authenticated platform-admin request, forwarding the query string. */
export async function platformProxy(
  method: string,
  path: string,
  req?: NextRequest,
  opts?: { body?: unknown; forwardQuery?: boolean },
): Promise<NextResponse> {
  const cookieStore = await cookies();
  const token = cookieStore.get("platform_token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const qs = opts?.forwardQuery && req ? req.nextUrl.search : "";
  const res = await fetch(`${API_BASE}/internal/platform${path}${qs}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: opts?.body !== undefined ? JSON.stringify(opts.body) : undefined,
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  return NextResponse.json(data, { status: res.status });
}

/** Proxy a public (unauthenticated) platform endpoint. */
export async function platformPublicProxy(
  method: string,
  path: string,
  req?: NextRequest,
  opts?: { body?: unknown; forwardQuery?: boolean },
): Promise<NextResponse> {
  const qs = opts?.forwardQuery && req ? req.nextUrl.search : "";
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/internal/platform${path}${qs}`, {
      method,
      headers: { "Content-Type": "application/json" },
      body: opts?.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ error: "API unreachable" }, { status: 502 });
  }
  const data = await res.json().catch(() => ({}));
  return NextResponse.json(data, { status: res.status });
}
