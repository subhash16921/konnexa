import { getContacts, getMembers, getTasksPage } from "@/lib/api";

import { TasksClient } from "./tasks-client";

export default async function TasksPage() {
  const [page, members, contacts] = await Promise.all([
    getTasksPage().catch(() => ({ items: [], nextCursor: null })),
    getMembers().catch(() => []),
    getContacts().catch(() => []),
  ]);

  return (
    <TasksClient
      initialTasks={page.items}
      initialCursor={page.nextCursor}
      members={members}
      contacts={contacts}
    />
  );
}
