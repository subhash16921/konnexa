"use client";

import { useEffect, useState } from "react";
import { Loader2, Trash2, Users } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export interface TeamEntry {
  id: string;
  name: string;
  member_count: number;
}

/** Team management (owner/admin). A supervisor placed in a team sees only that
 * team's call data; members are assigned from the Team list above. */
export function TeamsCard({ onChanged }: { onChanged?: (teams: TeamEntry[]) => void }) {
  const [teams, setTeams] = useState<TeamEntry[]>([]);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<TeamEntry | null>(null);

  async function load() {
    const res = await fetch("/api/teams");
    if (res.ok) {
      const t: TeamEntry[] = await res.json();
      setTeams(t);
      onChanged?.(t);
    }
  }
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await fetch("/api/teams", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim() }),
      });
      if (res.status === 201) {
        setName("");
        await load();
        toast.success("Team created");
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not create team");
      }
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!deleteTarget) return;
    const res = await fetch(`/api/teams/${deleteTarget.id}`, { method: "DELETE" });
    if (res.status === 204) {
      await load();
      toast.success("Team deleted");
    }
    setDeleteTarget(null);
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Users className="h-4 w-4 text-primary" />
          <CardTitle>Teams</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Group agents into teams (e.g. Sales North, Renewals). A supervisor placed in a team sees
          only that team&rsquo;s calls and reports; supervisors without a team keep the org-wide
          view. Assign members from the Team list above.
        </p>

        {teams.length > 0 && (
          <div className="divide-y rounded-md border text-sm">
            {teams.map((t) => (
              <div key={t.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <div>
                  <span className="font-medium">{t.name}</span>{" "}
                  <span className="text-xs text-muted-foreground">
                    {t.member_count} member{t.member_count === 1 ? "" : "s"}
                  </span>
                </div>
                <button
                  onClick={() => setDeleteTarget(t)}
                  className="text-muted-foreground transition-colors hover:text-rose-600"
                  aria-label={`Delete team ${t.name}`}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        )}

        <form onSubmit={add} className="flex gap-2 border-t pt-4">
          <Input
            placeholder="New team name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <Button type="submit" size="sm" disabled={saving || !name.trim()}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Create team"}
          </Button>
        </form>
      </CardContent>

      <ConfirmModal
        open={!!deleteTarget}
        heading={`Delete "${deleteTarget?.name}"?`}
        body="Members are detached (not removed). A detached supervisor regains the org-wide view."
        confirmLabel="Delete"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void remove()}
      />
    </Card>
  );
}
