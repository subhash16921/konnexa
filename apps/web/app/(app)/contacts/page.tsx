import { Suspense } from "react";

import { getContacts } from "@/lib/api";

import { ContactsClient } from "./contacts-client";

async function ContactsContent() {
  const initialContacts = await getContacts().catch(() => []);
  return <ContactsClient initialContacts={initialContacts} />;
}

export default function ContactsPage() {
  return (
    <Suspense>
      <ContactsContent />
    </Suspense>
  );
}
