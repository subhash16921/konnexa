import { NextRequest } from "next/server";

import { platformProxy } from "../../_proxy";

export async function PATCH(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const body = await req.json().catch(() => ({}));
  return platformProxy("PATCH", `/users/${id}`, req, { body });
}
