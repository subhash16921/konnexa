import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function POST(req: NextRequest) {
  const body = await req.json();

  let upstream: Response;
  try {
    upstream = await fetch(`${API}/v1/auth/login`, {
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
      { error: detail.detail ?? "Invalid credentials" },
      { status: upstream.status }
    );
  }

  const data = await upstream.json();
  // MFA is on: no token yet — hand the challenge back to the client, which
  // collects a code and calls /api/mfa-verify.
  if (data.mfa_required) {
    return NextResponse.json({ mfa_required: true, mfa_token: data.mfa_token });
  }
  const res = NextResponse.json({
    ok: true,
    enrollment_required: Boolean(data.enrollment_required),
  });
  res.cookies.set("token", data.access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "strict",
    path: "/",
    maxAge: 60 * 60 * 8, // 8 hours — matches jwt_expiry_hours
  });
  return res;
}
