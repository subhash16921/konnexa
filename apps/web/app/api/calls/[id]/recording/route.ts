import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const API = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// Binary passthrough — proxyJSON would corrupt the audio bytes. Range and
// length headers travel both ways so <audio> gets a duration bar and seeking.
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
  if (!res.ok || !res.body) {
    return NextResponse.json({ error: "Recording not available" }, { status: res.status });
  }
  const headers: Record<string, string> = {
    "Content-Type": res.headers.get("content-type") ?? "audio/mpeg",
    "Cache-Control": "private, max-age=3600",
    "Accept-Ranges": "bytes",
  };
  for (const h of ["content-length", "content-range"]) {
    const v = res.headers.get(h);
    if (v) headers[h] = v;
  }
  return new NextResponse(res.body, { status: res.status, headers });
}
