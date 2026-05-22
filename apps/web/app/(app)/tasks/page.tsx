import { ListFilter, Plus } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDue, getTasks } from "@/lib/api";

export default async function TasksPage() {
  const tasks = await getTasks().catch(() => []);

  return (
    <>
      <PageHeader
        title="Tasks"
        description="Follow-up work has its own lifecycle, owner, priority, due date, and connection to contacts or conversations."
        action={{ label: "New task", icon: Plus }}
      />

      <Card>
        <CardHeader>
          <CardTitle>Task queue</CardTitle>
          <Button variant="outline" size="sm">
            <ListFilter className="h-4 w-4" />
            Filter
          </Button>
        </CardHeader>
        <CardContent className="overflow-x-auto p-0">
          {tasks.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">No tasks yet.</p>
          ) : (
            <table className="w-full min-w-[720px] text-sm">
              <thead className="border-b bg-muted/60 text-left text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-medium">Task</th>
                  <th className="px-4 py-3 font-medium">Contact</th>
                  <th className="px-4 py-3 font-medium">Due</th>
                  <th className="px-4 py-3 font-medium">Priority</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {tasks.map((task) => (
                  <tr key={task.id}>
                    <td className="px-4 py-3 font-medium">{task.title}</td>
                    <td className="px-4 py-3 text-muted-foreground">
                      {task.contact_id ? task.contact_id.slice(0, 8) + "…" : "—"}
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">{formatDue(task.due_at)}</td>
                    <td className="px-4 py-3">
                      <Badge tone={task.priority === "high" ? "rose" : "slate"}>
                        {task.priority}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        tone={
                          task.status === "open"
                            ? "orange"
                            : task.status === "completed"
                              ? "emerald"
                              : "cyan"
                        }
                      >
                        {task.status}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </>
  );
}
