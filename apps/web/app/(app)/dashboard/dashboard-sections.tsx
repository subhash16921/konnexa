import { Suspense } from "react";
import Link from "next/link";
import { Bell, ClipboardList, MessageSquareText, PhoneCall, Send } from "lucide-react";

import { MetricCard } from "@/components/metric-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDue, getActiveCalls, getContacts, getConversations, getDashboardStats, getMe, getNumbers, getReports, getTasks } from "@/lib/api";
import { OnboardingChecklist } from "@/components/onboarding-checklist";

const LANE_LIMIT = 10;

export async function DashboardSections() {
  const me = await getMe();
  // Onboarding is an admin surface (its steps link to number assignment) —
  // don't fetch its inputs for agents at all.
  const isManager = me?.role === "owner" || me?.role === "admin";
  const [conversations, tasks, stats, contacts, numbers, report] = await Promise.all([
    getConversations().catch(() => []),
    getTasks().catch(() => []),
    getDashboardStats().catch(() => null),
    isManager ? getContacts().catch(() => []) : Promise.resolve([]),
    isManager ? getNumbers().catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
    isManager ? getReports(90).catch(() => null) : Promise.resolve(null),
  ]);

  const onboardingSteps = [
    {
      label: "Assign your phone number",
      done: numbers.items.some((n) => n.status === "active"),
      href: "/settings",
    },
    { label: "Add your first contact", done: contacts.length > 0, href: "/contacts" },
    {
      label: "Start a conversation",
      done: conversations.length > 0,
      href: "/inbox",
    },
    { label: "Make your first call", done: (report?.total_calls ?? 0) > 0, href: "/contacts" },
  ];

  // Customer-centric counts: a person with WhatsApp + SMS threads is ONE open
  // conversation, matching the inbox's grouped-by-contact view.
  const openConversations = new Set(
    conversations.filter((c) => c.status === "open").map((c) => c.contact_id),
  ).size;
  const slaBreachMs = 24 * 60 * 60 * 1000;
  const now = Date.now();
  const slaBreached = new Set(
    conversations
      .filter(
        (c) =>
          c.status === "open" &&
          now - new Date(c.last_message_at ?? c.created_at).getTime() > slaBreachMs,
      )
      .map((c) => c.contact_id),
  ).size;
  // "What needs attention now" = due today PLUS anything already overdue —
  // counting only today's date hides the most urgent bucket entirely.
  const endOfToday = new Date();
  endOfToday.setHours(23, 59, 59, 999);
  const dueTodayOrOverdue = tasks.filter(
    (t) => t.status !== "completed" && t.due_at !== null && new Date(t.due_at!) <= endOfToday
  );
  const tasksDueToday = dueTodayOrOverdue.length;
  const overdueCount = dueTodayOrOverdue.filter((t) => new Date(t.due_at!) < new Date()).length;
  const highPriorityTasks = tasks.filter(
    (t) => t.priority === "high" && t.status !== "completed"
  ).length;

  const metrics = [
    {
      label: "Open conversations",
      value: String(openConversations),
      change:
        openConversations === 0
          ? "None open"
          : `${openConversations} customer${openConversations > 1 ? "s" : ""} waiting`,
      tone: "text-primary",
      icon: MessageSquareText,
      href: "/inbox?status=open",
    },
    {
      label: "Follow-ups due",
      value: String(tasksDueToday),
      change: overdueCount > 0 ? `${overdueCount} overdue` : "Nothing overdue",
      tone: overdueCount > 0 ? "text-red-500" : "text-orange-500",
      icon: ClipboardList,
      href: "/tasks?due=today",
    },
    {
      label: "Open tasks",
      value: String(tasks.filter((t) => t.status !== "completed").length),
      change: highPriorityTasks > 0 ? `${highPriorityTasks} urgent` : "All on track",
      tone: "text-amber-500",
      icon: Bell,
      href: "/tasks",
    },
    {
      label: "Calls today",
      value: stats ? String(stats.calls_today) : "—",
      change: "Go to call log",
      tone: "text-accent",
      icon: PhoneCall,
      href: "/calls",
    },
    {
      label: "Messages today",
      value: stats ? String(stats.messages_today) : "—",
      change: "Sent & received",
      tone: "text-primary",
      icon: Send,
      href: "/inbox",
    },
  ];

  // One card per customer per lane — their channel threads fold together.
  const statusGroups: Record<string, string[]> = { open: [], pending: [], resolved: [] };
  const laneContacts: Record<string, Set<string>> = {
    open: new Set(),
    pending: new Set(),
    resolved: new Set(),
  };
  for (const conv of conversations) {
    const key = conv.status in statusGroups ? conv.status : "open";
    if (laneContacts[key].has(conv.contact_id)) continue;
    laneContacts[key].add(conv.contact_id);
    if (statusGroups[key].length < LANE_LIMIT) {
      statusGroups[key].push(
        conv.contact_display_name ?? conv.subject ?? conv.id.slice(0, 8),
      );
    }
  }
  const workflowLanes = [
    {
      title: "Open",
      count: laneContacts.open.size,
      items: statusGroups.open,
      href: "/inbox?status=open",
      breached: slaBreached,
    },
    {
      title: "Pending",
      count: laneContacts.pending.size,
      items: statusGroups.pending,
      href: "/inbox?status=pending",
      breached: 0,
    },
    {
      title: "Resolved",
      count: laneContacts.resolved.size,
      items: statusGroups.resolved,
      href: "/inbox?status=resolved",
      breached: 0,
    },
    {
      title: "All tasks",
      count: tasks.length,
      items: tasks.slice(0, LANE_LIMIT).map((t) => t.title),
      href: "/tasks",
      breached: 0,
    },
  ];

  const upcomingTasks = tasks
    .filter((t) => t.status !== "completed")
    .sort((a, b) => {
      if (!a.due_at) return 1;
      if (!b.due_at) return -1;
      return new Date(a.due_at).getTime() - new Date(b.due_at).getTime();
    })
    .slice(0, 8);

  return (
    <>
      {isManager && (
        <div className="mb-4">
          <OnboardingChecklist steps={onboardingSteps} />
        </div>
      )}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        {metrics.map((metric) => (
          <MetricCard key={metric.label} {...metric} />
        ))}
      </div>

      <Suspense fallback={
        <Card className="mt-5">
          <CardContent className="flex items-center gap-3 py-4">
            <div className="h-4 w-4 animate-pulse rounded-full bg-muted" />
            <div className="h-3 w-32 animate-pulse rounded bg-muted" />
          </CardContent>
        </Card>
      }>
        <ActiveCallsCard />
      </Suspense>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1fr_360px]">
        <Card>
          <CardHeader>
            <CardTitle>Workflow board</CardTitle>
            <Button variant="outline" size="sm" asChild>
              <Link href="/campaigns">
                <Send className="h-4 w-4" />
                Campaigns
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
              {workflowLanes.map((lane) => (
                <section key={lane.title} className="rounded-lg border bg-background p-3">
                  <div className="flex items-center justify-between gap-2">
                    <Link href={lane.href} className="truncate text-sm font-semibold hover:underline">
                      {lane.title}
                    </Link>
                    <div className="flex items-center gap-1">
                      {lane.breached > 0 && (
                        <Badge tone="orange" title={`${lane.breached} open >24h`}>
                          ⚠ {lane.breached}
                        </Badge>
                      )}
                      <Badge tone="slate">{lane.count}</Badge>
                    </div>
                  </div>
                  <div className="mt-3 max-h-64 space-y-2 overflow-y-auto">
                    {lane.items.length === 0 ? (
                      <p className="text-xs text-muted-foreground">Empty</p>
                    ) : (
                      lane.items.map((item, idx) => (
                        <div
                          key={`${item}-${idx}`}
                          className="rounded-md border bg-card px-3 py-2 text-xs leading-tight"
                        >
                          {item}
                        </div>
                      ))
                    )}
                    {lane.count > LANE_LIMIT && (
                      <Link
                        href={lane.href}
                        className="block pt-1 text-center text-xs text-muted-foreground hover:text-foreground"
                      >
                        +{lane.count - LANE_LIMIT} more
                      </Link>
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
                        {task.contact_id ? "Contact linked" : "No contact"}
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
            {tasks.filter((t) => t.status !== "completed").length > 8 && (
              <Link
                href="/tasks"
                className="block pt-1 text-center text-xs text-muted-foreground hover:text-foreground"
              >
                View all tasks →
              </Link>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

async function ActiveCallsCard() {
  const calls = await getActiveCalls().catch(() => []);
  if (calls.length === 0) return null;
  return (
    <Card className="border-emerald-200 bg-emerald-50/40 dark:border-emerald-900 dark:bg-emerald-950/20">
      <CardHeader>
        <div className="flex items-center gap-2">
          <span className="relative flex h-2.5 w-2.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
            <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-500" />
          </span>
          <CardTitle className="text-emerald-800 dark:text-emerald-300">
            Live calls — {calls.length} active
          </CardTitle>
        </div>
      </CardHeader>
      <CardContent>
        <div className="divide-y divide-emerald-100 dark:divide-emerald-900">
          {calls.map((call) => (
            <div key={call.id} className="flex items-center justify-between gap-3 py-2 text-sm">
              <div className="min-w-0">
                <p className="truncate font-medium text-emerald-900 dark:text-emerald-200">
                  {call.contact_name ?? call.from_number ?? call.to_number ?? "Unknown"}
                </p>
                <p className="text-xs text-emerald-700/70 dark:text-emerald-400">
                  {call.direction === "inbound" ? "Inbound" : "Outbound"} ·{" "}
                  {call.started_at
                    ? `${Math.floor((Date.now() - new Date(call.started_at).getTime()) / 60_000)}m`
                    : "Just started"}
                </p>
              </div>
              <Badge tone="emerald">in progress</Badge>
            </div>
          ))}
        </div>
        <Link
          href="/calls"
          className="mt-3 block text-center text-xs text-emerald-700 hover:text-emerald-900 dark:text-emerald-400"
        >
          View call log →
        </Link>
      </CardContent>
    </Card>
  );
}

export function DashboardSectionsSkeleton() {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        {[1, 2, 3, 4, 5].map((i) => (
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
