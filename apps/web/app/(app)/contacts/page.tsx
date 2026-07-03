import { Suspense } from "react";

import { getContacts, getTags } from "@/lib/api";

import { ContactsClient } from "./contacts-client";

async function ContactsContent() {
  const [initialContacts, initialTags] = await Promise.all([
    getContacts().catch(() => []),
    getTags().catch(() => []),
  ]);
  return <ContactsClient initialContacts={initialContacts} initialTags={initialTags} />;
}

export default function ContactsPage() {
  return (
    <Suspense>
      <ContactsContent />
    </Suspense>
  );
}
