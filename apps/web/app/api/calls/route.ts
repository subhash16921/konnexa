import { cookies } from "next/headers";
import { NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function authHeaders(): Promise<Record<string, string>> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function GET(req: Request) {
  const { searchParams } = new URL(req.url);
  const params = new URLSearchParams();
  if (searchParams.get("after")) params.set("after", searchParams.get("after")!);
  if (searchParams.get("limit")) params.set("limit", searchParams.get("limit")!);
  const qs = params.size ? `?${params}` : "";
  const res = await fetch(`${API}/v1/calls${qs}`, { headers: await authHeaders() });
  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}
