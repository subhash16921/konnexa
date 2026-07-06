import { platformProxy } from "../_proxy";

export async function GET() {
  return platformProxy("GET", "/stats");
}
