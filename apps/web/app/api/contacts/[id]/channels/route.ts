import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function handler(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  if (req.method === "POST") headers["Content-Type"] = "application/json";
  const body = req.method === "POST" ? await req.text() : undefined;
  const res = await fetch(`${API}/v1/contacts/${id}/channels`, {
    method: req.method,
    headers,
    body,
  });
  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}

export const GET = handler;
export const POST = handler;
