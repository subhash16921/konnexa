import { NextRequest } from "next/server";

import { proxyRequest } from "@/app/api/_proxy";

export async function GET(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  return proxyRequest(req, `/conversations/${id}/notes`);
}

export async function POST(
  req: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  return proxyRequest(req, `/conversations/${id}/notes`);
}
