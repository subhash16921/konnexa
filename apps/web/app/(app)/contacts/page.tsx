import { Suspense } from "react";

import { getContactsPage, getTags } from "@/lib/api";

import { ContactsClient } from "./contacts-client";

async function ContactsContent() {
  const [page, initialTags] = await Promise.all([
    getContactsPage().catch(() => ({ items: [], nextCursor: null })),
    getTags().catch(() => []),
  ]);
  return (
    <ContactsClient
      initialContacts={page.items}
      initialCursor={page.nextCursor}
      initialTags={initialTags}
    />
  );
}

export default function ContactsPage() {
  return (
    <Suspense>
      <ContactsContent />
    </Suspense>
  );
}
