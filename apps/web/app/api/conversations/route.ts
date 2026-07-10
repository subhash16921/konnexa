import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function authHeaders(): Promise<Record<string, string>> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function GET(req: NextRequest) {
  const upstreamUrl = new URL(`${API}/v1/conversations`);
  req.nextUrl.searchParams.forEach((value, key) => upstreamUrl.searchParams.set(key, value));
  const res = await fetch(upstreamUrl.toString(), { headers: await authHeaders() });
  const data = await res.json();
  const out = NextResponse.json(data, { status: res.status });
  // Forward the keyset pagination cursor so the client can request the next page.
  const nextCursor = res.headers.get("X-Next-Cursor");
  if (nextCursor) out.headers.set("X-Next-Cursor", nextCursor);
  return out;
}

export async function POST(req: NextRequest) {
  const body = await req.json();
  const res = await fetch(`${API}/v1/conversations`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}
