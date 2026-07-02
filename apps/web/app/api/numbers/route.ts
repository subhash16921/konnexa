import { type NextRequest } from "next/server";
import { proxyRequest } from "../_proxy";

export async function GET(req: NextRequest) {
  return proxyRequest(req, "/numbers");
}

export async function POST(req: NextRequest) {
  return proxyRequest(req, "/numbers/assign");
}
