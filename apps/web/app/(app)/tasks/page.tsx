import { getContacts, getMembers, getTasksPage } from "@/lib/api";

import { TasksClient } from "./tasks-client";

export default async function TasksPage({
  searchParams,
}: {
  searchParams: Promise<{ due?: string }>;
}) {
  const { due } = await searchParams;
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
      initialDue={due === "today" ? "today" : ""}
    />
  );
}
