import { Suspense } from "react";

import { getContacts, getConversations, getMembers } from "@/lib/api";

import { InboxClient } from "./inbox-client";

async function InboxContent() {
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

export default function InboxPage() {
  return (
    <Suspense>
      <InboxContent />
    </Suspense>
  );
}
