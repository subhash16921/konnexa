import { ListFilter, Plus } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { taskRows } from "@/lib/data";

export default function TasksPage() {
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
              {taskRows.map((task) => (
                <tr key={task.title}>
                  <td className="px-4 py-3 font-medium">{task.title}</td>
                  <td className="px-4 py-3 text-muted-foreground">{task.patient}</td>
                  <td className="px-4 py-3 text-muted-foreground">{task.due}</td>
                  <td className="px-4 py-3">
                    <Badge tone={task.priority === "High" ? "rose" : "slate"}>{task.priority}</Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={task.status === "Open" ? "orange" : "cyan"}>{task.status}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </>
  );
}

