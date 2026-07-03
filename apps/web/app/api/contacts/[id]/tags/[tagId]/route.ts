import { NextRequest } from "next/server";

import { proxyRequest } from "@/app/api/_proxy";

export async function DELETE(
  req: NextRequest,
  { params }: { params: Promise<{ id: string; tagId: string }> },
) {
  const { id, tagId } = await params;
  return proxyRequest(req, `/contacts/${id}/tags/${tagId}`);
}
