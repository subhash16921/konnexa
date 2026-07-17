"use client";

import { useEffect, useState } from "react";
import { PhoneCall } from "lucide-react";
import { toast } from "sonner";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface VoiceAccount {
  id: string;
  channel_type: string;
  phone_number: string;
  status: string;
  required_skill: string | null;
}

/** Map a required skill to each inbound voice number (owner/admin). Calls to
 * that number are routed preferentially to agents carrying the skill. */
export function VoiceRoutingCard() {
  const [accounts, setAccounts] = useState<VoiceAccount[]>([]);
  const [catalogue, setCatalogue] = useState<string[]>([]);

  useEffect(() => {
    fetch("/api/numbers/accounts?channel_type=voice")
      .then((r) => (r.ok ? r.json() : []))
      .then(setAccounts)
      .catch(() => {});
    fetch("/api/members/skills")
      .then((r) => (r.ok ? r.json() : []))
      .then(setCatalogue)
      .catch(() => {});
  }, []);

  async function setSkill(id: string, skill: string) {
    const res = await fetch(`/api/numbers/accounts/${id}/skill`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ required_skill: skill || null }),
    });
    if (res.ok) {
      const updated: VoiceAccount = await res.json();
      setAccounts((prev) => prev.map((a) => (a.id === id ? updated : a)));
      toast.success("Routing updated");
    } else {
      toast.error("Could not update routing");
    }
  }

  if (accounts.length === 0) return null;

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <PhoneCall className="h-4 w-4 text-primary" />
          <CardTitle>Voice routing (skills)</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">
          Send calls to a number to agents with a specific skill. If no skilled agent is free, the
          call still routes to any available agent. Manage each agent&rsquo;s skills in the Team
          list above.
        </p>
        <div className="divide-y rounded-md border text-sm">
          {accounts.map((a) => (
            <div key={a.id} className="flex items-center justify-between gap-3 px-3 py-2">
              <span className="font-mono">{a.phone_number}</span>
              <select
                className="rounded-md border border-input bg-background px-2 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
                value={a.required_skill ?? ""}
                onChange={(e) => void setSkill(a.id, e.target.value)}
              >
                <option value="">Any agent</option>
                {catalogue.map((s) => (
                  <option key={s} value={s}>
                    Requires: {s}
                  </option>
                ))}
                {a.required_skill && !catalogue.includes(a.required_skill) && (
                  <option value={a.required_skill}>Requires: {a.required_skill}</option>
                )}
              </select>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
