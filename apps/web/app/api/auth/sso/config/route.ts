import { NextRequest } from "next/server";
import { proxyRequest } from "../../../_proxy";

export async function GET(req: NextRequest) {
  return proxyRequest(req, "/auth/sso/config");
}
export async function PUT(req: NextRequest) {
  return proxyRequest(req, "/auth/sso/config");
}
export async function DELETE(req: NextRequest) {
  return proxyRequest(req, "/auth/sso/config");
}
