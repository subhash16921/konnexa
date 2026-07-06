import { NextRequest } from "next/server";

import { platformPublicProxy } from "../_proxy";

export async function POST(req: NextRequest) {
  const body = await req.json().catch(() => ({}));
  return platformPublicProxy("POST", "/forgot-password", req, { body });
}
