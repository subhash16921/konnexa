import { NextRequest } from "next/server";

import { platformProxy } from "../../../_proxy";

export async function POST(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return platformProxy("POST", `/users/${id}/resend-invite`, req);
}
