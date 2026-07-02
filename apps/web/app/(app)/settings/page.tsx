"use client";

import { useEffect, useState } from "react";
import {
  Bell,
  Copy,
  Loader2,
  Phone,
  Save,
  Trash2,
  UserMinus,
  UserPlus,
  Webhook,
} from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const TIMEZONES = [
  "UTC",
  "Asia/Kolkata",
  "Asia/Karachi",
  "Asia/Dhaka",
  "Asia/Dubai",
  "Asia/Riyadh",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "Africa/Lagos",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
];

interface OrgData {
  id: string;
  name: string;
  timezone: string;
}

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
  status?: string;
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
  const [org, setOrg] = useState<OrgData | null>(null);
  const [orgName, setOrgName] = useState("");
  const [orgTimezone, setOrgTimezone] = useState("");
  const [orgEditing, setOrgEditing] = useState(false);
  const [orgSaving, setOrgSaving] = useState(false);

  const [invites, setInvites] = useState<Invite[]>([]);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"staff" | "admin">("staff");
  const [inviting, setInviting] = useState(false);
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [deactivating, setDeactivating] = useState<string | null>(null);
  const [confirmDeactivate, setConfirmDeactivate] = useState<StaffMember | null>(null);

  const [codes, setCodes] = useState<DispositionCode[]>([]);
  const [newCode, setNewCode] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newTriggersDnc, setNewTriggersDnc] = useState(false);
  const [addingCode, setAddingCode] = useState(false);
  const [codeError, setCodeError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/organizations/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((d: OrgData | null) => {
        if (d) {
          setOrg(d);
          setOrgName(d.name ?? "");
          setOrgTimezone(d.timezone ?? "");
        }
      })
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

  async function loadCodes() {
    const res = await fetch("/api/organizations/me/disposition-codes").catch(() => null);
    if (res?.ok) setCodes(await res.json());
  }

  useEffect(() => {
    loadCodes();
  }, []);

  async function handleSaveOrg(e: React.FormEvent) {
    e.preventDefault();
    setOrgSaving(true);
    try {
      const res = await fetch("/api/organizations/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: orgName, timezone: orgTimezone }),
      });
      if (!res.ok) {
        const d = await res.json();
        toast.error(d.detail ?? "Failed to save organisation");
        return;
      }
      const updated: OrgData = await res.json();
      setOrg(updated);
      setOrgEditing(false);
      toast.success("Organisation saved");
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setOrgSaving(false);
    }
  }

  function cancelOrgEdit() {
    setOrgName(org?.name ?? "");
    setOrgTimezone(org?.timezone ?? "");
    setOrgEditing(false);
  }

  async function handleDeactivate(memberId: string) {
    setDeactivating(memberId);
    try {
      const res = await fetch(`/api/members/${memberId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: "inactive" }),
      });
      if (!res.ok) {
        toast.error("Failed to deactivate member");
        return;
      }
      setStaff((prev) =>
        prev.map((m) => (m.id === memberId ? { ...m, status: "inactive" } : m))
      );
      toast.success("Member deactivated");
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setDeactivating(null);
    }
  }

  async function handleAddCode(e: React.FormEvent) {
    e.preventDefault();
    if (!newCode.trim() || !newLabel.trim()) return;
    setCodeError(null);
    setAddingCode(true);
    try {
      const res = await fetch("/api/organizations/me/disposition-codes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: newCode.trim(),
          label: newLabel.trim(),
          triggers_dnc: newTriggersDnc,
        }),
      });
      if (!res.ok) {
        const d = await res.json();
        setCodeError(d.detail ?? "Failed to add disposition code");
        return;
      }
      setNewCode("");
      setNewLabel("");
      setNewTriggersDnc(false);
      await loadCodes();
      toast.success("Disposition code added");
    } catch {
      setCodeError("Could not connect to server");
    } finally {
      setAddingCode(false);
    }
  }

  async function handleDeleteCode(codeId: string) {
    try {
      const res = await fetch(`/api/organizations/me/disposition-codes/${codeId}`, {
        method: "DELETE",
      });
      if (res.ok || res.status === 204) {
        setCodes((prev) => prev.filter((c) => c.id !== codeId));
        toast.success("Code deleted");
      } else {
        toast.error("Failed to delete disposition code");
      }
    } catch {
      toast.error("Could not connect to server");
    }
  }

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    setInviteError(null);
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
        setInviteError(data.error ?? "Failed to create invite");
        return;
      }
      const base = window.location.origin;
      setInviteLink(`${base}/invite?token=${data.token}`);
      setInviteEmail("");
      loadData();
    } catch {
      setInviteError("Could not connect to server");
    } finally {
      setInviting(false);
    }
  }

  async function handleRevoke(id: string) {
    try {
      const res = await fetch(`/api/invites/${id}`, { method: "DELETE" });
      if (res.ok || res.status === 204) {
        loadData();
        toast.success("Invite revoked");
      } else {
        toast.error("Failed to revoke invite");
      }
    } catch {
      toast.error("Could not connect to server");
    }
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
        description="Organisation details, staff management, webhooks, and call configuration."
      />

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <div className="space-y-5">
          {/* Organization */}
          <Card>
            <CardHeader>
              <CardTitle>Organisation</CardTitle>
              {!orgEditing && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setOrgEditing(true)}
                  disabled={!org}
                >
                  Edit
                </Button>
              )}
            </CardHeader>
            <CardContent>
              {orgEditing ? (
                <form onSubmit={(e) => void handleSaveOrg(e)} className="grid gap-4 md:grid-cols-2">
                  <label className="space-y-2 text-sm font-medium text-muted-foreground">
                    Organisation name
                    <Input
                      value={orgName}
                      onChange={(e) => setOrgName(e.target.value)}
                      required
                    />
                  </label>
                  <label className="space-y-2 text-sm font-medium text-muted-foreground">
                    Timezone
                    <select
                      value={orgTimezone}
                      onChange={(e) => setOrgTimezone(e.target.value)}
                      className="mt-2 flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus:outline-none focus:ring-1 focus:ring-ring"
                    >
                      {!TIMEZONES.includes(orgTimezone) && orgTimezone && (
                        <option value={orgTimezone}>{orgTimezone}</option>
                      )}
                      {TIMEZONES.map((tz) => (
                        <option key={tz} value={tz}>{tz}</option>
                      ))}
                    </select>
                  </label>
                  <div className="flex gap-2 md:col-span-2">
                    <Button type="submit" size="sm" disabled={orgSaving}>
                      {orgSaving ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Save className="h-4 w-4" />
                      )}
                      {orgSaving ? "Saving…" : "Save"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={cancelOrgEdit}
                      disabled={orgSaving}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : (
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground">Organisation name</p>
                    <p className="text-sm">{org?.name ?? "—"}</p>
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground">Timezone</p>
                    <p className="text-sm">{org?.timezone ?? "—"}</p>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Staff & roles */}
          <Card>
            <CardHeader>
              <CardTitle>Staff &amp; roles</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {staff.length > 0 && (
                <div className="divide-y rounded-lg border">
                  {staff.map((member) => (
                    <div key={member.id} className="flex items-center justify-between gap-3 px-3 py-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{member.full_name}</p>
                        <p className="truncate text-xs text-muted-foreground">{member.email}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge tone={member.role === "admin" ? "cyan" : "slate"}>
                          {member.role}
                        </Badge>
                        {member.status === "inactive" ? (
                          <Badge tone="slate">inactive</Badge>
                        ) : (
                          <button
                            onClick={() => setConfirmDeactivate(member)}
                            disabled={deactivating === member.id}
                            className="text-muted-foreground hover:text-rose-600 disabled:opacity-50"
                            aria-label={`Deactivate ${member.full_name}`}
                            title="Deactivate member"
                          >
                            {deactivating === member.id ? (
                              <Loader2 className="h-4 w-4 animate-spin" />
                            ) : (
                              <UserMinus className="h-4 w-4" />
                            )}
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {pendingInvites.length > 0 && (
                <div>
                  <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">
                    Pending invites
                  </p>
                  <div className="divide-y rounded-lg border">
                    {pendingInvites.map((invite) => (
                      <div
                        key={invite.id}
                        className="flex items-center justify-between gap-3 px-3 py-2"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm">{invite.email}</p>
                          <p className="text-xs text-muted-foreground">
                            Expires {new Date(invite.expires_at).toLocaleDateString("en-IN")}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge tone="orange">{invite.role}</Badge>
                          <button
                            onClick={() => void handleRevoke(invite.id)}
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

              <form onSubmit={(e) => void handleInvite(e)} className="space-y-3 rounded-lg border bg-muted/30 p-4">
                <p className="text-sm font-medium">Invite a staff member</p>
                <div className="flex gap-2">
                  <Input
                    type="email"
                    placeholder="staff@example.com"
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
                {inviteError && (
                  <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
                    {inviteError}
                  </p>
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
                        {c.triggers_dnc && <Badge tone="rose">DNC</Badge>}
                        {c.is_default && <Badge tone="slate">default</Badge>}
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
                <p className="text-sm text-muted-foreground">No disposition codes yet.</p>
              )}

              <form
                onSubmit={(e) => void handleAddCode(e)}
                className="space-y-3 rounded-lg border bg-muted/30 p-4"
              >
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
                  <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
                    {codeError}
                  </p>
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
            <CardContent>
              <p className="text-sm text-muted-foreground">
                Webhook configuration coming soon — WhatsApp, appointment sync, and event log.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-primary" />
                <CardTitle>Notifications</CardTitle>
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">
                Notification rules coming soon — new message alerts, task reminders, and trigger workflows.
              </p>
            </CardContent>
          </Card>
        </div>
      </div>

      <ConfirmModal
        open={!!confirmDeactivate}
        heading="Deactivate member?"
        body={
          confirmDeactivate ? (
            <>
              <span className="font-medium text-foreground">{confirmDeactivate.full_name}</span>
              {" "}will lose access immediately. You can re-invite them later.
            </>
          ) : null
        }
        confirmLabel="Deactivate"
        onCancel={() => setConfirmDeactivate(null)}
        onConfirm={() => {
          if (confirmDeactivate) {
            void handleDeactivate(confirmDeactivate.id);
            setConfirmDeactivate(null);
          }
        }}
        busy={!!deactivating}
      />
    </>
  );
}
