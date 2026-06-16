import { NextRequest } from "next/server";
import { proxyRequest } from "../../_proxy";

export async function POST(req: NextRequest) {
  return proxyRequest(req, "/dialler/sessions");
}

export async function GET(req: NextRequest) {
  return proxyRequest(req, "/dialler/sessions");
}
