import { cookies } from "next/headers";
import { NextResponse } from "next/server";

const API = (
  process.env.API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000"
).replace(/\/$/, "");

export async function GET() {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  // Proxy the authoritative endpoint — it carries email/full_name, which the
  // JWT payload does not. org_id is kept as an alias of organization_id for
  // existing consumers (dialler page, settings).
  let upstream: Response;
  try {
    upstream = await fetch(`${API}/v1/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ error: "API unreachable" }, { status: 502 });
  }
  if (!upstream.ok) {
    return NextResponse.json({ error: "Unauthorized" }, { status: upstream.status });
  }
  const me = await upstream.json();
  return NextResponse.json({ ...me, org_id: me.organization_id });
}
