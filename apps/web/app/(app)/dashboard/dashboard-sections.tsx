import { Bell, CalendarDays, ClipboardList, MessageSquareText, Send } from "lucide-react";

import { MetricCard } from "@/components/metric-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDue, getAppointments, getConversations, getTasks, isToday } from "@/lib/api";

export async function DashboardSections() {
  const [conversations, tasks, appointments] = await Promise.all([
    getConversations().catch(() => []),
    getTasks().catch(() => []),
    getAppointments().catch(() => []),
  ]);

  const openConversations = conversations.filter((c) => c.status === "open").length;
  const tasksDueToday = tasks.filter(
    (t) => t.status !== "completed" && t.due_at !== null && isToday(t.due_at!)
  ).length;
  const appointmentsToday = appointments.filter((a) => isToday(a.starts_at)).length;
  const highPriorityTasks = tasks.filter(
    (t) => t.priority === "high" && t.status !== "completed"
  ).length;

  const metrics = [
    {
      label: "Open conversations",
      value: String(openConversations),
      change: openConversations === 0 ? "None open" : `${openConversations} active`,
      tone: "text-primary",
      icon: MessageSquareText,
    },
    {
      label: "Tasks due today",
      value: String(tasksDueToday),
      change: highPriorityTasks > 0 ? `${highPriorityTasks} high priority` : "None high priority",
      tone: "text-orange-500",
      icon: ClipboardList,
    },
    {
      label: "Appointments today",
      value: String(appointmentsToday),
      change: appointmentsToday === 0 ? "None scheduled" : "Scheduled",
      tone: "text-accent",
      icon: CalendarDays,
    },
    {
      label: "Recalls pending",
      value: "—",
      change: "Recall module coming soon",
      tone: "text-rose-500",
      icon: Bell,
    },
  ];

  const statusGroups: Record<string, string[]> = { open: [], pending: [], resolved: [] };
  for (const conv of conversations) {
    const key = conv.status in statusGroups ? conv.status : "open";
    if (statusGroups[key].length < 3) {
      statusGroups[key].push(conv.subject ?? conv.id.slice(0, 8));
    }
  }
  const workflowLanes = [
    { title: "Open", count: conversations.filter((c) => c.status === "open").length, items: statusGroups.open },
    { title: "Pending", count: conversations.filter((c) => c.status === "pending").length, items: statusGroups.pending },
    { title: "Resolved", count: conversations.filter((c) => c.status === "resolved").length, items: statusGroups.resolved },
    { title: "All tasks", count: tasks.length, items: tasks.slice(0, 3).map((t) => t.title) },
  ];

  const upcomingTasks = tasks
    .filter((t) => t.status !== "completed")
    .sort((a, b) => {
      if (!a.due_at) return 1;
      if (!b.due_at) return -1;
      return new Date(a.due_at).getTime() - new Date(b.due_at).getTime();
    })
    .slice(0, 6);

  return (
    <>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {metrics.map((metric) => (
          <MetricCard key={metric.label} {...metric} />
        ))}
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1fr_360px]">
        <Card>
          <CardHeader>
            <CardTitle>Workflow board</CardTitle>
            <Button variant="outline" size="sm">
              <Send className="h-4 w-4" />
              Run campaign
            </Button>
          </CardHeader>
          <CardContent>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
              {workflowLanes.map((lane) => (
                <section key={lane.title} className="rounded-lg border bg-background p-3">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="truncate text-sm font-semibold">{lane.title}</h2>
                    <Badge tone="slate">{lane.count}</Badge>
                  </div>
                  <div className="mt-3 space-y-2">
                    {lane.items.length === 0 ? (
                      <p className="text-xs text-muted-foreground">Empty</p>
                    ) : (
                      lane.items.map((item) => (
                        <div key={item} className="rounded-md border bg-card px-3 py-2 text-sm">
                          {item}
                        </div>
                      ))
                    )}
                  </div>
                </section>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Due work</CardTitle>
            <Badge tone="orange">
              {tasksDueToday > 0 ? `${tasksDueToday} today` : "No tasks today"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            {upcomingTasks.length === 0 ? (
              <p className="py-4 text-center text-sm text-muted-foreground">No open tasks.</p>
            ) : (
              upcomingTasks.map((task) => (
                <div key={task.id} className="rounded-lg border bg-background p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{task.title}</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {task.contact_id ? `Contact ${task.contact_id.slice(0, 8)}…` : "No contact"}
                      </p>
                    </div>
                    <Badge tone={task.priority === "high" ? "rose" : "slate"}>
                      {task.priority}
                    </Badge>
                  </div>
                  <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
                    <span>{formatDue(task.due_at)}</span>
                    <span>{task.status}</span>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export function DashboardSectionsSkeleton() {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-24 animate-pulse rounded-lg border bg-muted/40" />
        ))}
      </div>
      <div className="mt-5 grid gap-5 xl:grid-cols-[1fr_360px]">
        <div className="h-64 animate-pulse rounded-lg border bg-muted/40" />
        <div className="h-64 animate-pulse rounded-lg border bg-muted/40" />
      </div>
    </>
  );
}
