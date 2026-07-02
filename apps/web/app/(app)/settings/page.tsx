"use client";

import { useEffect, useState } from "react";
import {
  Bell,
  Check,
  ClipboardList,
  Copy,
  Loader2,
  MessageSquare,
  Mic,
  Phone,
  Plus,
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
  billing_access?: boolean;
}

interface DispositionCode {
  id: string;
  code: string;
  label: string;
  triggers_dnc: boolean;
  is_default: boolean;
  sort_order: number;
}

interface AuditEntry {
  id: string;
  actor_email: string | null;
  action: string;
  target_type: string;
  target_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

interface PhoneNumberEntry {
  phone_number: string;
  channel_types: string[];
  status: string;
}

interface PhoneNumberList {
  items: PhoneNumberEntry[];
  sms_webhook: string;
  voice_webhook: string;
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
  const [inviteRole, setInviteRole] = useState<"agent" | "supervisor" | "admin" | "viewer">("agent");
  const [currentUserRole, setCurrentUserRole] = useState<string>("agent");
  const [currentUserId, setCurrentUserId] = useState<string>("");
  const [inviting, setInviting] = useState(false);
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [deactivating, setDeactivating] = useState<string | null>(null);
  const [confirmDeactivate, setConfirmDeactivate] = useState<StaffMember | null>(null);

  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  const [phoneNumbers, setPhoneNumbers] = useState<PhoneNumberList | null>(null);
  const [newPhone, setNewPhone] = useState("");
  const [newPhoneChannels, setNewPhoneChannels] = useState<Record<string, boolean>>({
    sms: true,
    voice: true,
    whatsapp: false,
  });
  const [assigningPhone, setAssigningPhone] = useState(false);
  const [assignPhoneError, setAssignPhoneError] = useState<string | null>(null);
  const [confirmRemovePhone, setConfirmRemovePhone] = useState<string | null>(null);
  const [removingPhone, setRemovingPhone] = useState(false);
  const [copiedWebhook, setCopiedWebhook] = useState<string | null>(null);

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
      const [invRes, membRes, numsRes, meRes] = await Promise.all([
        fetch("/api/invites"),
        fetch("/api/staff"),
        fetch("/api/numbers"),
        fetch("/api/auth/me"),
      ]);
      if (invRes.ok) setInvites(await invRes.json());
      if (membRes.ok) setStaff(await membRes.json());
      if (numsRes.ok) setPhoneNumbers(await numsRes.json());
      if (meRes.ok) {
        const me = await meRes.json();
        setCurrentUserRole(me.role ?? "agent");
        setCurrentUserId(me.user_id ?? "");
      }
    } catch {
      // silently fail — empty state shown
    }
  }

  async function loadAuditLogs() {
    setAuditLoading(true);
    try {
      const res = await fetch("/api/audit-logs?limit=50");
      if (res.ok) setAuditLogs(await res.json());
    } catch { /* ignore */ } finally {
      setAuditLoading(false);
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

  function copyWebhook(url: string) {
    void navigator.clipboard.writeText(url);
    setCopiedWebhook(url);
    setTimeout(() => setCopiedWebhook(null), 2000);
  }

  async function handleAssignPhone(e: React.FormEvent) {
    e.preventDefault();
    setAssignPhoneError(null);
    const channels = Object.entries(newPhoneChannels)
      .filter(([, v]) => v)
      .map(([k]) => k);
    if (!channels.length) {
      setAssignPhoneError("Select at least one channel type");
      return;
    }
    setAssigningPhone(true);
    try {
      const res = await fetch("/api/numbers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phone_number: newPhone.trim(), channel_types: channels }),
      });
      if (!res.ok) {
        const d = await res.json() as { detail?: string };
        setAssignPhoneError(d.detail ?? "Failed to assign number");
        return;
      }
      setNewPhone("");
      setNewPhoneChannels({ sms: true, voice: true, whatsapp: false });
      const numsRes = await fetch("/api/numbers");
      if (numsRes.ok) setPhoneNumbers(await numsRes.json());
      toast.success("Number assigned");
    } catch {
      setAssignPhoneError("Could not connect to server");
    } finally {
      setAssigningPhone(false);
    }
  }

  async function handleRemovePhone() {
    if (!confirmRemovePhone) return;
    setRemovingPhone(true);
    try {
      const res = await fetch(`/api/numbers/${encodeURIComponent(confirmRemovePhone)}`, {
        method: "DELETE",
      });
      if (res.ok || res.status === 204) {
        setPhoneNumbers((prev) =>
          prev
            ? {
                ...prev,
                items: prev.items.filter((n) => n.phone_number !== confirmRemovePhone),
              }
            : prev,
        );
        toast.success("Number removed");
      } else {
        toast.error("Failed to remove number");
      }
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setRemovingPhone(false);
      setConfirmRemovePhone(null);
    }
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
                        <Badge
                          tone={
                            member.role === "owner"
                              ? "emerald"
                              : member.role === "admin"
                                ? "cyan"
                                : member.role === "supervisor"
                                  ? "orange"
                                  : member.role === "viewer"
                                    ? "slate"
                                    : "slate"
                          }
                        >
                          {member.role}
                        </Badge>
                        {member.billing_access && member.role !== "owner" && (
                          <span className="rounded-full bg-amber-100 px-1.5 py-0.5 text-xs font-medium text-amber-700 dark:bg-amber-900/30 dark:text-amber-400">
                            billing
                          </span>
                        )}
                        {currentUserRole === "owner" && member.role !== "owner" && (
                          <button
                            onClick={async () => {
                              await fetch(`/api/staff/${member.id}`, {
                                method: "PATCH",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({
                                  billing_access: !member.billing_access,
                                }),
                              });
                              void loadData();
                            }}
                            title={
                              member.billing_access ? "Revoke billing access" : "Grant billing access"
                            }
                            className="text-xs text-muted-foreground hover:text-amber-600"
                          >
                            {member.billing_access ? "Revoke billing" : "Grant billing"}
                          </button>
                        )}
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
                <p className="text-sm font-medium">Invite a team member</p>
                <div className="flex gap-2">
                  <Input
                    type="email"
                    placeholder="colleague@example.com"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    required
                    className="flex-1"
                  />
                  <select
                    value={inviteRole}
                    onChange={(e) =>
                      setInviteRole(
                        e.target.value as "agent" | "supervisor" | "admin" | "viewer",
                      )
                    }
                    className="rounded-md border bg-background px-3 text-sm"
                  >
                    <option value="agent">Agent</option>
                    <option value="supervisor">Supervisor</option>
                    {currentUserRole === "owner" && <option value="admin">Admin</option>}
                    <option value="viewer">Viewer (read-only)</option>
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

          {/* Audit log */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ClipboardList className="h-4 w-4 text-primary" />
                  <CardTitle>Audit log</CardTitle>
                </div>
                <Button variant="outline" size="sm" onClick={() => void loadAuditLogs()} disabled={auditLoading}>
                  {auditLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : "Load"}
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {auditLogs.length === 0 && !auditLoading && (
                <p className="text-sm text-muted-foreground">
                  Click Load to view the last 50 actions in your organisation.
                </p>
              )}
              {auditLogs.length > 0 && (
                <div className="divide-y rounded-lg border text-sm">
                  {auditLogs.map((entry) => (
                    <div key={entry.id} className="flex items-start justify-between gap-3 px-3 py-2.5">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-medium text-primary">{entry.action}</span>
                          <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
                            {entry.target_type}
                          </span>
                        </div>
                        <p className="mt-0.5 truncate text-xs text-muted-foreground">
                          {entry.actor_email ?? "system"}
                        </p>
                      </div>
                      <time className="shrink-0 text-xs text-muted-foreground" dateTime={entry.created_at}>
                        {new Date(entry.created_at).toLocaleString("en-IN", {
                          month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
                        })}
                      </time>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right column */}
        <div className="space-y-4">
          {/* Phone numbers */}
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Phone className="h-4 w-4 text-primary" />
                <CardTitle>Phone numbers</CardTitle>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Assigned numbers list */}
              {phoneNumbers && phoneNumbers.items.length > 0 ? (
                <div className="divide-y rounded-lg border">
                  {phoneNumbers.items.map((num) => (
                    <div key={num.phone_number} className="px-3 py-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-mono text-sm font-medium">{num.phone_number}</p>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {num.channel_types.includes("sms") && (
                              <span className="inline-flex items-center gap-1 rounded-full border bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700 dark:bg-blue-950/30 dark:text-blue-400">
                                <MessageSquare className="h-3 w-3" /> SMS
                              </span>
                            )}
                            {num.channel_types.includes("voice") && (
                              <span className="inline-flex items-center gap-1 rounded-full border bg-violet-50 px-2 py-0.5 text-xs font-medium text-violet-700 dark:bg-violet-950/30 dark:text-violet-400">
                                <Mic className="h-3 w-3" /> Voice
                              </span>
                            )}
                            {num.channel_types.includes("whatsapp") && (
                              <span className="inline-flex items-center gap-1 rounded-full border bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-400">
                                <Phone className="h-3 w-3" /> WhatsApp
                              </span>
                            )}
                            {num.status === "inactive" && (
                              <span className="rounded-full border bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                                inactive
                              </span>
                            )}
                          </div>
                        </div>
                        {num.status !== "inactive" && (
                          <button
                            onClick={() => setConfirmRemovePhone(num.phone_number)}
                            className="mt-0.5 shrink-0 text-muted-foreground hover:text-rose-600"
                            aria-label={`Remove ${num.phone_number}`}
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  No numbers assigned yet. Add one below.
                </p>
              )}

              {/* Webhook URLs */}
              {phoneNumbers && (
                <div className="space-y-2">
                  <p className="text-xs font-medium uppercase text-muted-foreground">
                    Twilio webhook URLs
                  </p>
                  {[
                    { label: "SMS / WhatsApp", url: phoneNumbers.sms_webhook },
                    { label: "Voice", url: phoneNumbers.voice_webhook },
                  ].map(({ label, url }) => (
                    <div key={label} className="rounded-lg border bg-muted/30 p-2">
                      <p className="mb-1 text-xs text-muted-foreground">{label}</p>
                      <div className="flex items-center gap-2">
                        <code className="flex-1 truncate text-xs">{url}</code>
                        <button
                          onClick={() => copyWebhook(url)}
                          className="shrink-0 text-muted-foreground hover:text-foreground"
                          aria-label="Copy webhook URL"
                        >
                          {copiedWebhook === url ? (
                            <Check className="h-3.5 w-3.5 text-emerald-600" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Assign form */}
              <form
                onSubmit={(e) => void handleAssignPhone(e)}
                className="space-y-3 rounded-lg border bg-muted/30 p-4"
              >
                <p className="text-sm font-medium">Assign a number</p>
                <Input
                  placeholder="+16168982171"
                  value={newPhone}
                  onChange={(e) => setNewPhone(e.target.value)}
                  required
                  pattern="^\+[1-9]\d{4,18}$"
                  title="E.164 format, e.g. +16168982171"
                  className="font-mono text-sm"
                />
                <div className="flex flex-wrap gap-3 text-sm">
                  {(["sms", "voice", "whatsapp"] as const).map((ch) => (
                    <label key={ch} className="flex items-center gap-1.5 capitalize">
                      <input
                        type="checkbox"
                        checked={newPhoneChannels[ch]}
                        onChange={(e) =>
                          setNewPhoneChannels((prev) => ({ ...prev, [ch]: e.target.checked }))
                        }
                        className="h-4 w-4 rounded border-gray-300"
                      />
                      {ch}
                    </label>
                  ))}
                </div>
                {assignPhoneError && (
                  <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
                    {assignPhoneError}
                  </p>
                )}
                <Button type="submit" size="sm" disabled={assigningPhone}>
                  {assigningPhone ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Plus className="h-4 w-4" />
                  )}
                  {assigningPhone ? "Assigning…" : "Assign number"}
                </Button>
              </form>
            </CardContent>
          </Card>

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
        open={!!confirmRemovePhone}
        heading="Remove phone number?"
        body={
          confirmRemovePhone ? (
            <>
              <span className="font-mono font-medium text-foreground">{confirmRemovePhone}</span>
              {" "}will stop receiving calls and messages immediately. You can re-assign it later.
            </>
          ) : null
        }
        confirmLabel="Remove"
        onCancel={() => setConfirmRemovePhone(null)}
        onConfirm={() => void handleRemovePhone()}
        busy={removingPhone}
      />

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
