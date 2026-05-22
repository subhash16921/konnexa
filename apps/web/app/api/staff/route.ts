import { cookies } from "next/headers";
import { NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function GET() {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;

  const res = await fetch(`${API}/v1/members`, {
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });

  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}
