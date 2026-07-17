import { NextRequest } from "next/server";

import { proxyRequest } from "@/app/api/_proxy";

export async function GET(req: NextRequest) {
  return proxyRequest(req, "/sla/policies");
}

export async function PUT(req: NextRequest) {
  return proxyRequest(req, "/sla/policies");
}
