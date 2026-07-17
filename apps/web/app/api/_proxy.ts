import { randomUUID } from "crypto";
import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

function requestId(req?: NextRequest): string {
  return req?.headers.get("x-request-id") ?? randomUUID();
}

export async function proxyJSON(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  req?: NextRequest,
): Promise<NextResponse> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rid = requestId(req);
  const res = await fetch(`${API}/v1${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Request-ID": rid,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal,
  });
  const data = await res.text();
  const headersOut: Record<string, string> = {
    "Content-Type": res.headers.get("content-type") ?? "application/json",
    "X-Request-ID": rid,
  };
  // Keyset pagination cursor (list endpoints) — forward so clients can page.
  const nextCursor = res.headers.get("X-Next-Cursor");
  if (nextCursor) headersOut["X-Next-Cursor"] = nextCursor;
  // File downloads (CSV export) — keep the filename the API chose.
  const disposition = res.headers.get("Content-Disposition");
  if (disposition) headersOut["Content-Disposition"] = disposition;
  return new NextResponse(data, { status: res.status, headers: headersOut });
}

export async function proxyRequest(req: NextRequest, path: string): Promise<NextResponse> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const rid = requestId(req);
  const contentType = req.headers.get("content-type") ?? "";
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    "X-Request-ID": rid,
  };
  if (!contentType.startsWith("multipart/")) {
    headers["Content-Type"] = contentType || "application/json";
  }

  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  const body = hasBody
    ? contentType.startsWith("multipart/")
      ? await req.formData()
      : await req.text()
    : undefined;

  const upstreamUrl = new URL(`${API}/v1${path}`);
  req.nextUrl.searchParams.forEach((value, key) => upstreamUrl.searchParams.set(key, value));

  const res = await fetch(upstreamUrl.toString(), {
    method: req.method,
    headers,
    body: body as BodyInit | undefined,
    cache: "no-store",
    signal: req.signal,
  });
  const data = await res.text();
  const headersOut: Record<string, string> = {
    "Content-Type": res.headers.get("content-type") ?? "application/json",
    "X-Request-ID": rid,
  };
  // Keyset pagination cursor (list endpoints) — forward so clients can page.
  const nextCursor = res.headers.get("X-Next-Cursor");
  if (nextCursor) headersOut["X-Next-Cursor"] = nextCursor;
  // File downloads (CSV export) — keep the filename the API chose.
  const disposition = res.headers.get("Content-Disposition");
  if (disposition) headersOut["Content-Disposition"] = disposition;
  return new NextResponse(data, { status: res.status, headers: headersOut });
}

export function getTokenFromCookieHeader(cookieHeader: string | null): string | null {
  if (!cookieHeader) return null;
  const match = cookieHeader.match(/(?:^|;\s*)token=([^;]+)/);
  return match ? match[1] : null;
}

export { API };
