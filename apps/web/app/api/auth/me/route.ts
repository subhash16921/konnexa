import { cookies } from "next/headers";
import { NextResponse } from "next/server";

export async function GET() {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  if (!token) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  try {
    const payload = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
    return NextResponse.json({
      user_id: payload.sub as string,
      org_id: payload.org_id as string,
      role: payload.role as string,
    });
  } catch {
    return NextResponse.json({ error: "Invalid token" }, { status: 401 });
  }
}
