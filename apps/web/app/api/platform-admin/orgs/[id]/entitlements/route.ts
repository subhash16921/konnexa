import { NextRequest } from "next/server";

import { platformProxy } from "../../../_proxy";

export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return platformProxy("GET", `/orgs/${id}/entitlements`, req);
}

export async function PATCH(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const body = await req.json().catch(() => ({}));
  return platformProxy("PATCH", `/orgs/${id}/entitlements`, req, { body });
}
