import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function handler(
  req: NextRequest,
  { params }: { params: Promise<{ id: string; chId: string }> },
) {
  const { id, chId } = await params;
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  if (req.method === "PATCH") headers["Content-Type"] = "application/json";
  const body = req.method === "PATCH" ? await req.text() : undefined;
  const res = await fetch(`${API}/v1/contacts/${id}/channels/${chId}`, {
    method: req.method,
    headers,
    body,
  });
  if (res.status === 204) return new NextResponse(null, { status: 204 });
  const data = await res.json();
  return NextResponse.json(data, { status: res.status });
}

export const PATCH = handler;
export const DELETE = handler;
