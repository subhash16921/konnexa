import { NextRequest } from "next/server";

import { platformProxy } from "../../../_proxy";

export async function POST(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return platformProxy("POST", `/orgs/${id}/provision-retry`, req);
}
