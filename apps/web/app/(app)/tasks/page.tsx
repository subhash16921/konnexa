import { getContacts, getMembers, getTasks } from "@/lib/api";

import { TasksClient } from "./tasks-client";

export default async function TasksPage() {
  const [initialTasks, members, contacts] = await Promise.all([
    getTasks().catch(() => []),
    getMembers().catch(() => []),
    getContacts().catch(() => []),
  ]);

  return <TasksClient initialTasks={initialTasks} members={members} contacts={contacts} />;
}
