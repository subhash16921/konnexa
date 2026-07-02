import { type NextRequest, NextResponse } from "next/server";

const API_BASE = process.env.API_BASE_URL ?? "http://localhost:8000";

function internalHeaders(req: NextRequest) {
  return {
    "Content-Type": "application/json",
    "x-internal-key": req.headers.get("x-internal-key") ?? "",
  };
}

export async function GET(req: NextRequest) {
  const res = await fetch(`${API_BASE}/internal/orgs`, {
    headers: internalHeaders(req),
  });
  const data = await res.json().catch(() => ({}));
  return NextResponse.json(data, { status: res.status });
}

export async function POST(req: NextRequest) {
  const body = await req.json().catch(() => ({}));
  const res = await fetch(`${API_BASE}/internal/orgs`, {
    method: "POST",
    headers: internalHeaders(req),
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  return NextResponse.json(data, { status: res.status });
}
