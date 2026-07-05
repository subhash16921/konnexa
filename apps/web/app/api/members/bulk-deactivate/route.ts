import { NextRequest } from "next/server";

import { proxyRequest } from "@/app/api/_proxy";

export async function POST(req: NextRequest) {
  return proxyRequest(req, "/members/bulk-deactivate");
}
