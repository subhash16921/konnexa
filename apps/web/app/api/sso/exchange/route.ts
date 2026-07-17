import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function POST(req: NextRequest) {
  const { code, state } = await req.json();
  const bind = req.cookies.get("sso_bind")?.value ?? "";
  const res = await fetch(`${API}/v1/auth/sso/exchange`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Cookie: `sso_bind=${bind}` },
    body: JSON.stringify({ code, state }),
  }).catch(() => null);
  if (!res || !res.ok) {
    const d = await res?.json().catch(() => ({}));
    return NextResponse.json({ error: d?.detail ?? "SSO sign-in failed" }, { status: res?.status ?? 502 });
  }
  const { access_token } = await res.json();
  const out = NextResponse.json({ ok: true });
  out.cookies.set("token", access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 8,
  });
  out.cookies.set("sso_bind", "", { path: "/", maxAge: 0 }); // clear the binding
  return out;
}
