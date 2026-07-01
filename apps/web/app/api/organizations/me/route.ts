import { NextRequest } from "next/server";

import { proxyRequest } from "@/app/api/_proxy";

export async function GET(req: NextRequest) {
  return proxyRequest(req, "/organizations/me");
}

export async function PATCH(req: NextRequest) {
  return proxyRequest(req, "/organizations/me");
}
