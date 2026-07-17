"use client";

import { useEffect, useState } from "react";
import { Loader2, Timer } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface PolicyEntry {
  priority: string;
  first_response_minutes: number | null;
  resolution_minutes: number | null;
}

const ORDER = ["urgent", "high", "normal", "low"];

/** Per-priority SLA targets (owner/admin). Blank = no SLA for that cell. */
export function SlaCard() {
  const [policies, setPolicies] = useState<PolicyEntry[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetch("/api/sla/policies")
      .then((r) => (r.ok ? r.json() : []))
      .then((p: PolicyEntry[]) =>
        setPolicies([...p].sort((a, b) => ORDER.indexOf(a.priority) - ORDER.indexOf(b.priority))),
      )
      .catch(() => {});
  }, []);

  function setField(priority: string, field: keyof PolicyEntry, value: string) {
    const n = value === "" ? null : Math.max(0, Number(value) || 0);
    setPolicies((prev) =>
      prev.map((p) => (p.priority === priority ? { ...p, [field]: n } : p)),
    );
  }

  async function save() {
    setSaving(true);
    try {
      const res = await fetch("/api/sla/policies", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ policies }),
      });
      if (res.ok) {
        setPolicies(await res.json());
        toast.success("SLA targets saved");
      } else {
        toast.error("Could not save SLA targets");
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Timer className="h-4 w-4 text-primary" />
          <CardTitle>Service levels (SLA)</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Target response and resolution times per conversation priority, in minutes. Leave blank
          for no target. Breaches show up in Reports.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase text-muted-foreground">
                <th className="pb-2 pr-4 font-medium">Priority</th>
                <th className="pb-2 pr-4 font-medium">First response (min)</th>
                <th className="pb-2 font-medium">Resolution (min)</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.priority} className="border-t">
                  <td className="py-2 pr-4 font-medium capitalize">{p.priority}</td>
                  <td className="py-2 pr-4">
                    <Input
                      type="number"
                      min={0}
                      className="w-28"
                      value={p.first_response_minutes ?? ""}
                      onChange={(e) => setField(p.priority, "first_response_minutes", e.target.value)}
                      placeholder="—"
                    />
                  </td>
                  <td className="py-2">
                    <Input
                      type="number"
                      min={0}
                      className="w-28"
                      value={p.resolution_minutes ?? ""}
                      onChange={(e) => setField(p.priority, "resolution_minutes", e.target.value)}
                      placeholder="—"
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Button size="sm" onClick={save} disabled={saving}>
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Save SLA targets"}
        </Button>
      </CardContent>
    </Card>
  );
}
