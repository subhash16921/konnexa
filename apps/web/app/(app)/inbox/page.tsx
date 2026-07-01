import { getContacts, getConversations, getMembers } from "@/lib/api";

import { InboxClient } from "./inbox-client";

export default async function InboxPage() {
  const [initialConversations, initialContacts, members] = await Promise.all([
    getConversations().catch(() => []),
    getContacts().catch(() => []),
    getMembers().catch(() => []),
  ]);
  return (
    <InboxClient
      initialConversations={initialConversations}
      initialContacts={initialContacts}
      members={members}
    />
  );
}
