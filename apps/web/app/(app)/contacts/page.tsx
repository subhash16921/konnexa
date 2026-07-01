import { getContacts } from "@/lib/api";

import { ContactsClient } from "./contacts-client";

export default async function ContactsPage() {
  const initialContacts = await getContacts().catch(() => []);
  return <ContactsClient initialContacts={initialContacts} />;
}
