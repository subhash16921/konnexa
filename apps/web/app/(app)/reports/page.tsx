import Link from "next/link";
import { BarChart2, MessageSquareText, Phone, CheckSquare, Send } from "lucide-react";

import { DateRangePicker } from "@/components/date-range-picker";
import { ExportCsvButton } from "@/components/export-csv-button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TeamFilter } from "@/components/team-filter";
import { getAgentReport, getReports, getSLAReport, getTeams } from "@/lib/api";
import type { DayCount } from "@/lib/api";

// ── mini bar chart (pure CSS) ─────────────────────────────────────────────────

function BarChart({ data, color = "bg-primary" }: { data: DayCount[]; color?: string }) {
  const max = Math.max(...data.map((d) => d.count), 1);
  const labelEvery = Math.ceil(data.length / 6);
  return (
    <div className="flex h-36 items-end gap-px">
      {data.map((d, i) => (
        <div key={d.date} className="group relative flex flex-1 flex-col items-center justify-end">
          <div
            className={`w-full rounded-t ${color} transition-all`}
            style={{ height: `${Math.max(2, (d.count / max) * 100)}%` }}
          />
          {i % labelEvery === 0 && (
            <span className="mt-1 hidden text-[9px] text-muted-foreground sm:block">
              {d.date.slice(5)}
            </span>
          )}
          {/* tooltip */}
          <div className="pointer-events-none absolute bottom-full mb-1 hidden rounded bg-foreground px-1.5 py-0.5 text-[10px] text-background group-hover:block">
            {d.count}
          </div>
        </div>
      ))}
    </div>
  );
}

// ── stat card ─────────────────────────────────────────────────────────────────

function StatCard({
  label,
  value,
  sub,
  icon: Icon,
  tone,
  href,
}: {
  label: string;
  value: string | number;
  sub?: string;
  icon: React.ElementType;
  tone: string;
  href?: string;
}) {
  const inner = (
    <Card className="transition-shadow hover:shadow-sm">
      <CardContent className="flex items-center gap-4 p-5">
        <div className={`rounded-lg p-2.5 ${tone}`}>
          <Icon className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <p className="text-2xl font-bold tabular-nums">{value}</p>
          <p className="truncate text-sm text-muted-foreground">{label}</p>
          {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
        </div>
      </CardContent>
    </Card>
  );
  return href ? <Link href={href}>{inner}</Link> : inner;
}

// ── horizontal progress bar ───────────────────────────────────────────────────

function ProgressRow({ label, value, max, color }: { label: string; value: number; max: number; color: string }) {
  const pct = max === 0 ? 0 : Math.round((value / max) * 100);
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-sm">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-medium tabular-nums">{value}</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
        <div className={`h-full rounded-full ${color} transition-all`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

// ── period selector ───────────────────────────────────────────────────────────

const PERIOD_OPTIONS = [
  { value: "7", label: "7d" },
  { value: "30", label: "30d" },
  { value: "90", label: "90d" },
  { value: "365", label: "1y" },
];

function PeriodSelector({ current }: { current: number }) {
  return (
    <div className="flex overflow-hidden rounded-md border text-sm">
      {PERIOD_OPTIONS.map((opt) => (
        <Link
          key={opt.value}
          href={`/reports?period=${opt.value}`}
          className={
            current === Number(opt.value)
              ? "bg-primary px-3 py-1.5 font-medium text-primary-foreground"
              : "px-3 py-1.5 text-muted-foreground hover:text-foreground"
          }
        >
          {opt.label}
        </Link>
      ))}
    </div>
  );
}

// ── page ──────────────────────────────────────────────────────────────────────

export default async function ReportsPage({
  searchParams,
}: {
  searchParams: Promise<{ period?: string; from?: string; to?: string; team?: string }>;
}) {
  const { period: periodParam, from, to, team } = await searchParams;
  const period = Math.min(365, Math.max(1, Number(periodParam) || 30));
  const custom = Boolean(from || to);

  // 403 (agents/viewers: team table is supervisor+) hides the card; any OTHER
  // failure must be visible to supervisors, not silently identical to 403.
  const [r, agentsResult, teams, sla] = await Promise.all([
    getReports(period, from, to, team).catch(() => null),
    getAgentReport(period, team).then(
      (rows) => ({ rows, failed: false }),
      (err: unknown) => ({
        rows: [],
        failed: !(err instanceof Error && err.message.includes("403")),
      }),
    ),
    getTeams().catch(() => []),
    getSLAReport(period, team).catch(() => null),
  ]);
  const agents = agentsResult.rows;

  if (!r) {
    return (
      <div className="flex flex-col gap-3 py-20 text-center">
        <BarChart2 className="mx-auto h-8 w-8 text-muted-foreground/40" />
        <p className="text-sm text-muted-foreground">Could not load report data.</p>
      </div>
    );
  }

  const answerRate =
    r.total_calls === 0
      ? null
      : Math.round((r.calls_completed / r.total_calls) * 100);

  const taskCompletionRate =
    r.tasks_open + r.tasks_completed === 0
      ? null
      : Math.round((r.tasks_completed / (r.tasks_open + r.tasks_completed)) * 100);

  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-normal">
            {r.scope === "personal" ? "Your activity" : "Reports"}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {r.scope === "personal"
              ? `Your conversations, calls, tasks and messages — last ${r.period_days} days`
              : r.scope === "team"
                ? `Your team — last ${r.period_days} days`
                : `Organisation-wide — last ${r.period_days} days`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ExportCsvButton report={r} />
          <a
            href={`/api/reports/calls.csv?${custom ? `from_date=${from ?? ""}&to_date=${to ?? ""}` : `days=${period}`}`}
            className="rounded-md border px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground"
          >
            Export calls
          </a>
          {r.scope === "org" && teams.length > 0 && <TeamFilter teams={teams} current={team} />}
          <DateRangePicker from={from} to={to} />
          {!custom && <PeriodSelector current={period} />}
        </div>
      </div>

      {/* Summary metric cards */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total conversations"
          value={r.total_conversations}
          sub={`${r.conversations_open} open · ${r.conversations_resolved} resolved`}
          icon={MessageSquareText}
          tone="bg-primary/10 text-primary"
          href="/inbox"
        />
        <StatCard
          label="Total calls"
          value={r.total_calls}
          sub={answerRate !== null ? `${answerRate}% answer rate` : undefined}
          icon={Phone}
          tone="bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-400"
          href="/calls"
        />
        <StatCard
          label="Tasks completed"
          value={r.tasks_completed}
          sub={taskCompletionRate !== null ? `${taskCompletionRate}% completion rate` : undefined}
          icon={CheckSquare}
          tone="bg-orange-100 text-orange-700 dark:bg-orange-950 dark:text-orange-400"
          href="/tasks"
        />
        <StatCard
          label="Messages sent"
          value={r.messages_sent}
          sub={`${r.messages_received} received`}
          icon={Send}
          tone="bg-cyan-100 text-cyan-700 dark:bg-cyan-950 dark:text-cyan-400"
          href="/inbox"
        />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        {/* Conversation volume chart */}
        <Card>
          <CardHeader>
            <CardTitle>Conversation volume</CardTitle>
            <Badge tone="slate">{r.period_days}d</Badge>
          </CardHeader>
          <CardContent>
            {r.total_conversations === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">No conversations yet.</p>
            ) : (
              <BarChart data={r.conversations_by_day} color="bg-primary/70" />
            )}
          </CardContent>
        </Card>

        {/* Call breakdown */}
        <Card>
          <CardHeader>
            <CardTitle>Call breakdown</CardTitle>
            {answerRate !== null && (
              <Badge tone={answerRate >= 70 ? "emerald" : answerRate >= 40 ? "orange" : "rose"}>
                {answerRate}% answered
              </Badge>
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            {r.total_calls === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">No calls yet.</p>
            ) : (
              <>
                <ProgressRow label="Completed" value={r.calls_completed} max={r.total_calls} color="bg-emerald-500" />
                <ProgressRow label="Missed / No answer" value={r.calls_missed} max={r.total_calls} color="bg-rose-500" />
                <ProgressRow
                  label="Other"
                  value={r.total_calls - r.calls_completed - r.calls_missed}
                  max={r.total_calls}
                  color="bg-slate-400"
                />
                <div className="mt-2 flex gap-4 pt-2 text-sm">
                  <div>
                    <span className="font-medium">{r.calls_inbound}</span>
                    <span className="ml-1 text-muted-foreground">inbound</span>
                  </div>
                  <div>
                    <span className="font-medium">{r.calls_outbound}</span>
                    <span className="ml-1 text-muted-foreground">outbound</span>
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        {/* Task health */}
        <Card>
          <CardHeader>
            <CardTitle>Task health</CardTitle>
            {r.tasks_high_priority > 0 && (
              <Badge tone="rose">{r.tasks_high_priority} high priority</Badge>
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            <ProgressRow
              label="Open"
              value={r.tasks_open}
              max={r.tasks_open + r.tasks_completed}
              color="bg-orange-400"
            />
            <ProgressRow
              label={`Completed (last ${r.period_days}d)`}
              value={r.tasks_completed}
              max={r.tasks_open + r.tasks_completed}
              color="bg-emerald-500"
            />
            {taskCompletionRate !== null && (
              <p className="text-sm text-muted-foreground">
                Completion rate:{" "}
                <span className={`font-medium ${taskCompletionRate >= 60 ? "text-emerald-600" : "text-orange-600"}`}>
                  {taskCompletionRate}%
                </span>
              </p>
            )}
          </CardContent>
        </Card>

        {/* Message channel split */}
        <Card>
          <CardHeader>
            <CardTitle>Message volume</CardTitle>
            <Badge tone="slate">{r.period_days}d</Badge>
          </CardHeader>
          <CardContent className="space-y-4">
            {r.messages_sent + r.messages_received === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">No messages yet.</p>
            ) : (
              <>
                <ProgressRow
                  label="Outbound (sent)"
                  value={r.messages_sent}
                  max={r.messages_sent + r.messages_received}
                  color="bg-primary/70"
                />
                <ProgressRow
                  label="Inbound (received)"
                  value={r.messages_received}
                  max={r.messages_sent + r.messages_received}
                  color="bg-cyan-500"
                />
                <p className="text-sm text-muted-foreground">
                  Total:{" "}
                  <span className="font-medium text-foreground">
                    {r.messages_sent + r.messages_received}
                  </span>{" "}
                  messages
                </p>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {agentsResult.failed && (
        <p className="mt-6 text-sm text-muted-foreground">
          Team activity failed to load — refresh to retry.
        </p>
      )}
      {sla && (sla.considered > 0 || sla.first_response_breached > 0) && (
        <Card className="mt-6">
          <CardHeader>
            <CardTitle>Service levels (SLA)</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <SlaStat label="First-response breaches" value={sla.first_response_breached} tone="rose" />
              <SlaStat label="First-response at risk" value={sla.first_response_at_risk} tone="amber" />
              <SlaStat label="Resolution breaches" value={sla.resolution_breached} tone="rose" />
              <SlaStat label="Resolution at risk" value={sla.resolution_at_risk} tone="amber" />
            </div>
            <p className="mt-3 text-xs text-muted-foreground">
              Across {sla.considered} conversation{sla.considered === 1 ? "" : "s"} in the period.
              Set targets in Settings → Service levels.
            </p>
          </CardContent>
        </Card>
      )}

      {/* Per-agent activity (supervisor view) */}
      {agents.length > 0 && (
        <Card className="mt-6">
          <CardHeader>
            <CardTitle>Team activity</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto p-0">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="border-b bg-muted/40 text-left text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-medium">Agent</th>
                  <th className="px-4 py-3 font-medium">Calls</th>
                  <th className="px-4 py-3 font-medium">Talk time</th>
                  <th className="px-4 py-3 font-medium">Messages sent</th>
                  <th className="px-4 py-3 font-medium">Resolved</th>
                  <th className="px-4 py-3 font-medium">Tasks done</th>
                  <th className="px-4 py-3 font-medium">Tasks open</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {agents.map((a) => (
                  <tr key={a.user_id}>
                    <td className="px-4 py-3 font-medium">{a.full_name}</td>
                    <td className="px-4 py-3">{a.calls_made}</td>
                    <td className="px-4 py-3">{a.call_minutes} min</td>
                    <td className="px-4 py-3">{a.messages_sent}</td>
                    <td className="px-4 py-3">{a.conversations_resolved}</td>
                    <td className="px-4 py-3">{a.tasks_completed}</td>
                    <td className="px-4 py-3">{a.tasks_open}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </>
  );
}

function SlaStat({ label, value, tone }: { label: string; value: number; tone: "rose" | "amber" }) {
  const color =
    value === 0
      ? "text-muted-foreground"
      : tone === "rose"
        ? "text-rose-600 dark:text-rose-400"
        : "text-amber-600 dark:text-amber-400";
  return (
    <div className="rounded-lg border p-4">
      <p className="text-xs uppercase text-muted-foreground">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${color}`}>{value}</p>
    </div>
  );
}
