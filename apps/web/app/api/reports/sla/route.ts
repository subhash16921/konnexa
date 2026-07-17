import { NextRequest } from "next/server";

import { proxyRequest } from "@/app/api/_proxy";

export async function GET(req: NextRequest) {
  const url = new URL(req.url);
  return proxyRequest(req, `/reports/sla${url.search}`);
}
