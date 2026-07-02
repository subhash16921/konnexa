import { type NextRequest } from "next/server";
import { proxyRequest } from "../../_proxy";

export async function DELETE(
  req: NextRequest,
  { params }: { params: Promise<{ phone: string }> },
) {
  const { phone } = await params;
  return proxyRequest(req, `/numbers/${encodeURIComponent(phone)}`);
}
