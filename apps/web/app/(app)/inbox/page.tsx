import { Suspense } from "react";

import { getContacts, getConversationsPage, getMembers } from "@/lib/api";

import { InboxClient } from "./inbox-client";

async function InboxContent() {
  const [page, initialContacts, members] = await Promise.all([
    getConversationsPage().catch(() => ({ items: [], nextCursor: null })),
    getContacts().catch(() => []),
    getMembers().catch(() => []),
  ]);
  return (
    <InboxClient
      initialConversations={page.items}
      initialCursor={page.nextCursor}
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
