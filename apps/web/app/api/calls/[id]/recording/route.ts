import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// Binary passthrough — proxyJSON would corrupt the audio bytes. The API is a
// real RFC-7233 range server; mirror its status (200/206/416) and range
// headers exactly or the browser's seek bar breaks.
export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const range = req.headers.get("range");
  const res = await fetch(`${API}/v1/calls/${id}/recording`, {
    headers: {
      Authorization: `Bearer ${token}`,
      ...(range ? { Range: range } : {}),
    },
    cache: "no-store",
  });

  const headers: Record<string, string> = {};
  for (const h of ["content-type", "content-length", "content-range", "accept-ranges"]) {
    const v = res.headers.get(h);
    if (v) headers[h] = v;
  }
  if (res.ok || res.status === 416) {
    headers["Cache-Control"] = "private, max-age=3600";
    return new NextResponse(res.body, { status: res.status, headers });
  }
  return NextResponse.json({ error: "Recording not available" }, { status: res.status });
}
