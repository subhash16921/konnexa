import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function POST(req: NextRequest) {
  const body = await req.json();

  // seat_limit defaults to 5 if not provided by client
  if (!body.seat_limit) body.seat_limit = 5;

  let upstream: Response;
  try {
    upstream = await fetch(`${API}/v1/auth/register`, {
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
      { error: detail.detail ?? "Registration failed" },
      { status: upstream.status }
    );
  }

  // Registration succeeded — auto-login to set the httpOnly cookie
  const { access_token } = await upstream.json();
  const res = NextResponse.json({ ok: true });
  res.cookies.set("token", access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "strict",
    path: "/",
    maxAge: 60 * 60 * 8,
  });
  return res;
}
