// Force dynamic so Container Apps liveness probe never gets a cached 200
// from a stale static build — each probe hits the live Next.js process.
export const dynamic = "force-dynamic";

export async function GET() {
  return Response.json({
    status: "ok",
    version: process.env.BUILD_TAG ?? "local",
  });
}

