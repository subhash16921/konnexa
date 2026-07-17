import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// Given an email, ask the API for the IdP authorize URL for that domain.
// The API sets an httpOnly `sso_bind` cookie we must relay to the browser.
export async function POST(req: NextRequest) {
  const { email } = await req.json();
  const origin = req.nextUrl.origin;
  const redirect_uri = `${origin}/sso/callback`;
  const res = await fetch(`${API}/v1/auth/sso/authorize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, redirect_uri }),
  }).catch(() => null);
  if (!res || !res.ok) {
    return NextResponse.json({ error: "no_sso" }, { status: res?.status ?? 502 });
  }
  const out = NextResponse.json(await res.json());
  const setCookie = res.headers.get("set-cookie");
  if (setCookie) out.headers.set("set-cookie", setCookie);
  return out;
}
