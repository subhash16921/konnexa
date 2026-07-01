import { getContacts, getConversations } from "@/lib/api";

import { InboxClient } from "./inbox-client";

export default async function InboxPage() {
  const [initialConversations, initialContacts] = await Promise.all([
    getConversations().catch(() => []),
    getContacts().catch(() => []),
  ]);
  return (
    <InboxClient
      initialConversations={initialConversations}
      initialContacts={initialContacts}
    />
  );
}
