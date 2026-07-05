import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function GET(req: NextRequest) {
  const token = req.nextUrl.searchParams.get("token");
  if (!token) return NextResponse.json({ error: "Missing token" }, { status: 400 });

  const res = await fetch(`${API}/v1/auth/set-password?token=${encodeURIComponent(token)}`);
  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}
