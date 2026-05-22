import { Plus, Send } from "lucide-react";

import { MetricCard } from "@/components/metric-card";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { metrics, taskRows, workflowLanes } from "@/lib/data";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Clinic communication, task load, appointment movement, and recall pressure across the active organization."
        action={{ label: "New task", icon: Plus }}
      />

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
                    {lane.items.map((item) => (
                      <div key={item} className="rounded-md border bg-card px-3 py-2 text-sm">
                        {item}
                      </div>
                    ))}
                  </div>
                </section>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Due work</CardTitle>
            <Badge tone="orange">Today</Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            {taskRows.map((task) => (
              <div key={task.title} className="rounded-lg border bg-background p-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{task.title}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{task.patient}</p>
                  </div>
                  <Badge tone={task.priority === "High" ? "rose" : "slate"}>{task.priority}</Badge>
                </div>
                <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
                  <span>{task.due}</span>
                  <span>{task.status}</span>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

