"use client";

import { useEffect, useState } from "react";
import { Bell, Copy, Phone, Save, Trash2, UserPlus, Webhook } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface Invite {
  id: string;
  email: string;
  role: string;
  expires_at: string;
  accepted_at: string | null;
}

interface StaffMember {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
}

interface DispositionCode {
  id: string;
  code: string;
  label: string;
  triggers_dnc: boolean;
  is_default: boolean;
  sort_order: number;
}

export default function SettingsPage() {
  const [orgId, setOrgId] = useState<string | null>(null);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"staff" | "admin">("staff");
  const [inviting, setInviting] = useState(false);
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const [codes, setCodes] = useState<DispositionCode[]>([]);
  const [newCode, setNewCode] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newTriggersDnc, setNewTriggersDnc] = useState(false);
  const [addingCode, setAddingCode] = useState(false);
  const [codeError, setCodeError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (d?.org_id) setOrgId(d.org_id); })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadData();
  }, []);

  async function loadData() {
    try {
      const [invRes, membRes] = await Promise.all([
        fetch("/api/invites"),
        fetch("/api/staff"),
      ]);
      if (invRes.ok) setInvites(await invRes.json());
      if (membRes.ok) setStaff(await membRes.json());
    } catch {
      // silently fail — empty state shown
    }
  }

  async function loadCodes(id: string) {
    const res = await fetch(`/api/organizations/${id}/disposition-codes`).catch(() => null);
    if (res?.ok) setCodes(await res.json());
  }

  useEffect(() => {
    if (orgId) loadCodes(orgId);
  }, [orgId]);

  async function handleAddCode(e: React.FormEvent) {
    e.preventDefault();
    if (!orgId || !newCode.trim() || !newLabel.trim()) return;
    setCodeError(null);
    setAddingCode(true);
    try {
      const res = await fetch(`/api/organizations/${orgId}/disposition-codes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: newCode.trim(), label: newLabel.trim(), triggers_dnc: newTriggersDnc }),
      });
      if (!res.ok) {
        const d = await res.json();
        setCodeError(d.detail ?? "Failed to add disposition code");
        return;
      }
      setNewCode("");
      setNewLabel("");
      setNewTriggersDnc(false);
      await loadCodes(orgId);
    } catch {
      setCodeError("Could not connect to server");
    } finally {
      setAddingCode(false);
    }
  }

  async function handleDeleteCode(codeId: string) {
    if (!orgId) return;
    await fetch(`/api/organizations/${orgId}/disposition-codes/${codeId}`, { method: "DELETE" });
    setCodes((prev) => prev.filter((c) => c.id !== codeId));
  }

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setInviteLink(null);
    setInviting(true);
    try {
      const res = await fetch("/api/invites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error ?? "Failed to create invite");
        return;
      }
      const base = window.location.origin;
      setInviteLink(`${base}/invite?token=${data.token}`);
      setInviteEmail("");
      loadData();
    } catch {
      setError("Could not connect to server");
    } finally {
      setInviting(false);
    }
  }

  async function handleRevoke(id: string) {
    await fetch(`/api/invites/${id}`, { method: "DELETE" });
    loadData();
  }

  function copyLink() {
    if (!inviteLink) return;
    navigator.clipboard.writeText(inviteLink);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  const pendingInvites = invites.filter((i) => !i.accepted_at);

  return (
    <>
      <PageHeader
        title="Settings"
        description="Tenant, staff, WhatsApp channel, webhook, template sync, and dental workflow configuration."
        action={{ label: "Save", icon: Save }}
      />

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <div className="space-y-5">
          {/* Organization */}
          <Card>
            <CardHeader>
              <CardTitle>Organization</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 md:grid-cols-2">
              <label className="space-y-2 text-sm font-medium text-muted-foreground">
                Clinic name
                <Input defaultValue="Konnexa Dental Clinic" disabled className="bg-muted cursor-not-allowed" />
              </label>
              <label className="space-y-2 text-sm font-medium text-muted-foreground">
                Timezone
                <Input defaultValue="Asia/Kolkata" disabled className="bg-muted cursor-not-allowed" />
              </label>
              <label className="space-y-2 text-sm font-medium text-muted-foreground">
                WhatsApp provider
                <Input defaultValue="Meta Cloud API" disabled className="bg-muted cursor-not-allowed" />
              </label>
              <label className="space-y-2 text-sm font-medium text-muted-foreground">
                Reminder window
                <Input defaultValue="24 hours before appointment" disabled className="bg-muted cursor-not-allowed" />
              </label>
            </CardContent>
          </Card>

          {/* Staff & roles */}
          <Card>
            <CardHeader>
              <CardTitle>Staff & roles</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Current members */}
              {staff.length > 0 && (
                <div className="divide-y rounded-lg border">
                  {staff.map((member) => (
                    <div key={member.id} className="flex items-center justify-between gap-3 px-3 py-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{member.full_name}</p>
                        <p className="truncate text-xs text-muted-foreground">{member.email}</p>
                      </div>
                      <Badge tone={member.role === "admin" ? "cyan" : "slate"}>{member.role}</Badge>
                    </div>
                  ))}
                </div>
              )}

              {/* Pending invites */}
              {pendingInvites.length > 0 && (
                <div>
                  <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">Pending invites</p>
                  <div className="divide-y rounded-lg border">
                    {pendingInvites.map((invite) => (
                      <div key={invite.id} className="flex items-center justify-between gap-3 px-3 py-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm">{invite.email}</p>
                          <p className="text-xs text-muted-foreground">
                            Expires {new Date(invite.expires_at).toLocaleDateString("en-IN")}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge tone="orange">{invite.role}</Badge>
                          <button
                            onClick={() => handleRevoke(invite.id)}
                            className="text-muted-foreground hover:text-rose-600"
                            aria-label="Revoke invite"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Invite form */}
              <form onSubmit={handleInvite} className="space-y-3 rounded-lg border bg-muted/30 p-4">
                <p className="text-sm font-medium">Invite a staff member</p>
                <div className="flex gap-2">
                  <Input
                    type="email"
                    placeholder="staff@clinic.com"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    required
                    className="flex-1"
                  />
                  <select
                    value={inviteRole}
                    onChange={(e) => setInviteRole(e.target.value as "staff" | "admin")}
                    className="rounded-md border bg-background px-3 text-sm"
                  >
                    <option value="staff">Staff</option>
                    <option value="admin">Admin</option>
                  </select>
                </div>
                {error && (
                  <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
                )}
                {inviteLink && (
                  <div className="rounded-md border bg-background p-3">
                    <p className="mb-2 text-xs text-muted-foreground">
                      Share this link with the staff member:
                    </p>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 truncate text-xs">{inviteLink}</code>
                      <Button type="button" variant="outline" size="sm" onClick={copyLink}>
                        <Copy className="h-3 w-3" />
                        {copied ? "Copied!" : "Copy"}
                      </Button>
                    </div>
                  </div>
                )}
                <Button type="submit" size="sm" disabled={inviting}>
                  <UserPlus className="h-4 w-4" />
                  {inviting ? "Creating…" : "Create invite link"}
                </Button>
              </form>
            </CardContent>
          </Card>
          {/* Disposition codes */}
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Phone className="h-4 w-4 text-primary" />
                <CardTitle>Disposition codes</CardTitle>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {codes.length > 0 ? (
                <div className="divide-y rounded-lg border">
                  {codes.map((c) => (
                    <div key={c.id} className="flex items-center justify-between gap-3 px-3 py-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{c.label}</p>
                        <p className="font-mono text-xs text-muted-foreground">{c.code}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        {c.triggers_dnc && (
                          <Badge tone="rose">DNC</Badge>
                        )}
                        {c.is_default && (
                          <Badge tone="slate">default</Badge>
                        )}
                        <button
                          onClick={() => void handleDeleteCode(c.id)}
                          className="text-muted-foreground hover:text-rose-600"
                          aria-label={`Delete disposition code ${c.code}`}
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  No disposition codes yet. Add one below.
                </p>
              )}

              <form onSubmit={(e) => void handleAddCode(e)} className="space-y-3 rounded-lg border bg-muted/30 p-4">
                <p className="text-sm font-medium">Add disposition code</p>
                <div className="flex gap-2">
                  <Input
                    placeholder="Code (e.g. no_answer)"
                    value={newCode}
                    onChange={(e) => setNewCode(e.target.value)}
                    required
                    className="w-36 font-mono text-sm"
                  />
                  <Input
                    placeholder="Label (e.g. No Answer)"
                    value={newLabel}
                    onChange={(e) => setNewLabel(e.target.value)}
                    required
                    className="flex-1"
                  />
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={newTriggersDnc}
                    onChange={(e) => setNewTriggersDnc(e.target.checked)}
                    className="h-4 w-4 rounded border-gray-300"
                  />
                  Automatically add to DNC list when applied
                </label>
                {codeError && (
                  <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{codeError}</p>
                )}
                <Button type="submit" size="sm" disabled={addingCode}>
                  {addingCode ? "Adding…" : "Add code"}
                </Button>
              </form>
            </CardContent>
          </Card>
        </div>

        {/* Right column */}
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Webhook className="h-4 w-4 text-primary" />
                <CardTitle>Webhooks</CardTitle>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              {["WhatsApp — Meta Cloud API", "Appointment sync — PMS", "View event log"].map((row) => (
                <Button key={row} variant="outline" className="w-full justify-start">
                  {row}
                </Button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-primary" />
                <CardTitle>Notifications</CardTitle>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              {["New message alerts", "Task due reminders", "No-show triggers"].map((row) => (
                <Button key={row} variant="outline" className="w-full justify-start">
                  {row}
                </Button>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
