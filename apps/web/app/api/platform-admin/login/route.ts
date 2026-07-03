import { NextRequest, NextResponse } from "next/server";

const API_BASE = (process.env.API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function POST(req: NextRequest) {
  const body = await req.json().catch(() => ({}));

  let upstream: Response;
  try {
    upstream = await fetch(`${API_BASE}/internal/platform/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    return NextResponse.json({ error: "API unreachable" }, { status: 502 });
  }

  if (!upstream.ok) {
    const detail = await upstream.json().catch(() => ({}));
    return NextResponse.json(
      { error: (detail as { detail?: string }).detail ?? "Invalid credentials" },
      { status: upstream.status }
    );
  }

  const data = (await upstream.json()) as { access_token: string; platform_role: string };
  const res = NextResponse.json({ ok: true, platform_role: data.platform_role });

  // Store platform token in its own httpOnly cookie — completely separate from the
  // customer "token" cookie so the two identity planes can never mix.
  res.cookies.set("platform_token", data.access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "strict",
    path: "/",
    maxAge: 60 * 60 * 4, // 4 hours — matches platform JWT TTL
  });

  return res;
}
