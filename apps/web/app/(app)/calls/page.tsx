import { getCalls } from "@/lib/api";

import { CallsClient } from "./calls-client";

const LIMIT = 50;

export default async function CallsPage() {
  const initialCalls = await getCalls(LIMIT).catch(() => []);
  return (
    <CallsClient
      initialCalls={initialCalls}
      initialHasMore={initialCalls.length === LIMIT}
    />
  );
}
