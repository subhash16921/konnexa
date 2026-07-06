import { NextRequest } from "next/server";

import { platformProxy } from "../_proxy";

export async function GET(req: NextRequest) {
  return platformProxy("GET", "/audit", req, { forwardQuery: true });
}
