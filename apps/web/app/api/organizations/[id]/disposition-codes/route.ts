import { NextRequest } from "next/server";
import { proxyRequest } from "../../../_proxy";

export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyRequest(req, `/organizations/${id}/disposition-codes`);
}

export async function POST(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyRequest(req, `/organizations/${id}/disposition-codes`);
}
