import { NextRequest } from "next/server";
import { proxyRequest } from "../../../../_proxy";

export async function PATCH(
  req: NextRequest,
  { params }: { params: Promise<{ id: string; codeId: string }> },
) {
  const { id, codeId } = await params;
  return proxyRequest(req, `/organizations/${id}/disposition-codes/${codeId}`);
}

export async function DELETE(
  req: NextRequest,
  { params }: { params: Promise<{ id: string; codeId: string }> },
) {
  const { id, codeId } = await params;
  return proxyRequest(req, `/organizations/${id}/disposition-codes/${codeId}`);
}
