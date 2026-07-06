import { NextRequest } from "next/server";

import { platformPublicProxy } from "../_proxy";

export async function GET(req: NextRequest) {
  return platformPublicProxy("GET", "/set-password", req, { forwardQuery: true });
}
