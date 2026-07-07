import { NextRequest } from "next/server";

import { platformProxy } from "../../../_proxy";

export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return platformProxy("GET", `/orgs/${id}/usage`, req, { forwardQuery: true });
}
