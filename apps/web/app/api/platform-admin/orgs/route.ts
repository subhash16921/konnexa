import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API_BASE = (process.env.API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function platformAuth(): Promise<{ token: string } | NextResponse> {
  const cookieStore = await cookies();
  const token = cookieStore.get("platform_token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  return { token };
}

export async function GET(req: NextRequest) {
  const auth = await platformAuth();
  if (auth instanceof NextResponse) return auth;

  const res = await fetch(`${API_BASE}/internal/platform/orgs${req.nextUrl.search}`, {
    headers: { Authorization: `Bearer ${auth.token}` },
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  return NextResponse.json(data, { status: res.status });
}

export async function POST(req: NextRequest) {
  const auth = await platformAuth();
  if (auth instanceof NextResponse) return auth;

  const body = await req.json().catch(() => ({}));
  const res = await fetch(`${API_BASE}/internal/platform/orgs`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${auth.token}`,
    },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  return NextResponse.json(data, { status: res.status });
}
