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
  UserPlus,
  Webhook,
} from "lucide-react";
import { toast } from "sonner";

import { ApiKeysCard } from "@/components/api-keys-card";
import { AutoReplySettings } from "@/components/auto-reply-settings";
import { ChangePasswordCard } from "@/components/change-password-card";
import { ConfirmModal } from "@/components/confirm-modal";
import { CustomFieldsCard } from "@/components/custom-fields-card";
import { DataPrivacyCard } from "@/components/data-privacy-card";
import { LeadSourcesCard } from "@/components/lead-sources-card";
import { MemberSkillsEditor } from "@/components/member-skills-editor";
import { MfaCard } from "@/components/mfa-card";
import { SlaCard } from "@/components/sla-card";
import { SSOCard } from "@/components/sso-card";
import { TeamsCard, type TeamEntry } from "@/components/teams-card";
import { VoiceRoutingCard } from "@/components/voice-routing-card";
import { WebhooksCard } from "@/components/webhooks-card";
import { ActionMenu } from "@/components/ui/action-menu";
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
  seat_limit: number;
  lifecycle_stages?: string[] | null;
  inbox_visibility?: string;
  agents_claim_unassigned?: boolean;
  require_mfa?: boolean;
  entitlements?: Record<string, boolean>;
}

// Same seven service ids as the platform (channel:direction + ai_assist).
const SERVICE_LABELS: [string, string][] = [
  ["voice:inbound", "Voice · Inbound"],
  ["voice:outbound", "Voice · Outbound"],
  ["sms:inbound", "SMS · Inbound"],
  ["sms:outbound", "SMS · Outbound"],
  ["whatsapp:inbound", "WhatsApp · Inbound"],
  ["whatsapp:outbound", "WhatsApp · Outbound"],
  ["ai_assist", "AI Assist"],
];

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
  team_id?: string | null;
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
  const [orgLoadFailed, setOrgLoadFailed] = useState(false);
  const [orgName, setOrgName] = useState("");
  const [orgTimezone, setOrgTimezone] = useState("");
  const [orgStages, setOrgStages] = useState("");
  const [orgEditing, setOrgEditing] = useState(false);
  const [orgSaving, setOrgSaving] = useState(false);

  const [accessSaving, setAccessSaving] = useState(false);

  const [invites, setInvites] = useState<Invite[]>([]);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [teams, setTeams] = useState<TeamEntry[]>([]);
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
  const [selectedMembers, setSelectedMembers] = useState<Set<string>>(new Set());
  const [confirmBulkDeactivate, setConfirmBulkDeactivate] = useState(false);
  const [bulkDeactivating, setBulkDeactivating] = useState(false);
  const [csvImporting, setCsvImporting] = useState(false);
  const [csvPreview, setCsvPreview] = useState<{ full_name: string; email: string; role: string }[] | null>(null);
  const [csvError, setCsvError] = useState<string | null>(null);
  const [csvResults, setCsvResults] = useState<{ email: string; full_name: string; success: boolean; token?: string; error?: string }[] | null>(null);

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
          setOrgStages((d.lifecycle_stages ?? []).join(", "));
        } else {
          setOrgLoadFailed(true);
        }
      })
      .catch(() => setOrgLoadFailed(true));
  }, []);

  useEffect(() => {
    loadData();
  }, []);

  async function loadData() {
    try {
      const meRes = await fetch("/api/auth/me");
      let manager = false;
      if (meRes.ok) {
        const me = await meRes.json();
        setCurrentUserRole(me.role ?? "agent");
        setCurrentUserId(me.user_id ?? "");
        manager = me.role === "owner" || me.role === "admin";
      }
      // Management data only for the management view — agents got 403 console
      // noise and the full roster/webhook URLs in their network tab.
      if (!manager) return;
      const [invRes, membRes, numsRes] = await Promise.all([
        fetch("/api/invites"),
        fetch("/api/staff"),
        fetch("/api/numbers"),
      ]);
      if (invRes.ok) setInvites(await invRes.json());
      if (membRes.ok) setStaff(await membRes.json());
      if (numsRes.ok) setPhoneNumbers(await numsRes.json());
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

  async function saveTeamAccess(patch: {
    inbox_visibility?: string;
    agents_claim_unassigned?: boolean;
    require_mfa?: boolean;
  }) {
    setAccessSaving(true);
    try {
      const res = await fetch("/api/organizations/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (!res.ok) {
        const d = await res.json();
        toast.error(d.detail ?? "Failed to save team access");
        return;
      }
      const updated: OrgData = await res.json();
      setOrg(updated);
      toast.success("Team access updated");
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setAccessSaving(false);
    }
  }

  async function handleSaveOrg(e: React.FormEvent) {
    e.preventDefault();
    setOrgSaving(true);
    try {
      const res = await fetch("/api/organizations/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: orgName,
          timezone: orgTimezone,
          // Explicit null clears custom stages back to the platform default;
          // omitting the key would silently keep the old vocabulary.
          lifecycle_stages: orgStages.trim()
            ? orgStages.split(",").map((x) => x.trim()).filter(Boolean)
            : null,
        }),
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
    setOrgStages((org?.lifecycle_stages ?? []).join(", "));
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

  async function handleReactivate(memberId: string) {
    try {
      const res = await fetch(`/api/members/${memberId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: "active" }),
      });
      if (!res.ok) {
        toast.error("Failed to reactivate member");
        return;
      }
      setStaff((prev) =>
        prev.map((m) => (m.id === memberId ? { ...m, status: "active" } : m))
      );
      toast.success("Member reactivated");
    } catch {
      toast.error("Could not connect to server");
    }
  }

  async function handleBulkDeactivate() {
    setBulkDeactivating(true);
    try {
      const res = await fetch("/api/members/bulk-deactivate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ member_ids: [...selectedMembers] }),
      });
      if (!res.ok) {
        toast.error("Failed to deactivate members");
        return;
      }
      const data = await res.json() as { deactivated: number };
      setStaff((prev) =>
        prev.map((m) => (selectedMembers.has(m.id) ? { ...m, status: "inactive" } : m))
      );
      setSelectedMembers(new Set());
      toast.success(`${data.deactivated} member${data.deactivated !== 1 ? "s" : ""} deactivated`);
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setBulkDeactivating(false);
      setConfirmBulkDeactivate(false);
    }
  }

  function handleCsvFile(e: React.ChangeEvent<HTMLInputElement>) {
    setCsvError(null);
    setCsvPreview(null);
    setCsvResults(null);
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = ev.target?.result as string;
      const lines = text.trim().split(/\r?\n/);
      if (lines.length < 2) {
        setCsvError("CSV must have a header row and at least one data row.");
        return;
      }
      const header = lines[0].split(",").map((h) => h.trim().toLowerCase());
      const nameIdx = header.indexOf("full_name");
      const emailIdx = header.indexOf("email");
      const roleIdx = header.indexOf("role");
      if (nameIdx === -1 || emailIdx === -1) {
        setCsvError("CSV must have columns: full_name, email, role");
        return;
      }
      const validRoles = new Set(["agent", "supervisor", "admin", "viewer"]);
      const rows = lines.slice(1).map((line) => {
        const cols = line.split(",").map((c) => c.trim().replace(/^"|"$/g, ""));
        return {
          full_name: cols[nameIdx] ?? "",
          email: cols[emailIdx] ?? "",
          role: validRoles.has(cols[roleIdx]) ? cols[roleIdx] : "agent",
        };
      }).filter((r) => r.email);
      if (rows.length === 0) {
        setCsvError("No valid rows found in the CSV.");
        return;
      }
      setCsvPreview(rows);
    };
    reader.readAsText(file);
  }

  async function handleCsvImport() {
    if (!csvPreview) return;
    setCsvImporting(true);
    setCsvError(null);
    try {
      const res = await fetch("/api/invites/bulk", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(csvPreview),
      });
      if (!res.ok) {
        const d = await res.json() as { detail?: string };
        setCsvError(d.detail ?? "Import failed");
        return;
      }
      const data = await res.json() as {
        invited: { email: string; full_name: string; success: boolean; token?: string }[];
        failed: { email: string; full_name: string; success: boolean; error?: string }[];
      };
      setCsvResults([...data.invited, ...data.failed]);
      setCsvPreview(null);
      if (data.invited.length > 0) {
        toast.success(`${data.invited.length} invite${data.invited.length !== 1 ? "s" : ""} created`);
        void loadData();
      }
    } catch {
      setCsvError("Could not connect to server");
    } finally {
      setCsvImporting(false);
    }
  }

  function downloadCsvTemplate() {
    const csv = "full_name,email,role\nJane Smith,jane@company.com,agent\nJohn Doe,john@company.com,supervisor";
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "members-template.csv";
    a.click();
    URL.revokeObjectURL(url);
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

  const isManager = currentUserRole === "owner" || currentUserRole === "admin";

  // Agents/supervisors/viewers get personal settings only — org configuration,
  // numbers, subscription, and the staff roster are management surfaces
  // (Talkdesk/Aircall default agent roles cannot view or configure settings).
  if (!isManager) {
    return (
      <>
        <PageHeader title="Settings" description="Your personal preferences." />
        <div className="max-w-xl space-y-5">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-primary" />
                <CardTitle>Notifications</CardTitle>
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">
                Browser alerts for incoming calls and new inbound messages are controlled by the
                bell icon in the top bar — enable it once per device.
              </p>
            </CardContent>
          </Card>
          <ChangePasswordCard />
          <MfaCard />
          <p className="text-sm text-muted-foreground">
            Organisation settings, phone numbers, and team management are handled by your
            workspace admin.
          </p>
        </div>
      </>
    );
  }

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
              {/* PATCH /organizations/me is owner/admin-only (ID-38) — agents
                  previously saw the button and got a 403 only on save. */}
              {!orgEditing && (currentUserRole === "owner" || currentUserRole === "admin") && (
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
                  <label className="space-y-2 text-sm font-medium text-muted-foreground md:col-span-2">
                    Pipeline stages
                    <Input
                      value={orgStages}
                      onChange={(e) => setOrgStages(e.target.value)}
                      placeholder="lead, prospect, customer, inactive"
                    />
                    <span className="block text-xs font-normal">
                      Comma-separated, in pipeline order — used everywhere contacts show a stage.
                    </span>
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

          {/* Subscription — read-only entitlement state (server enforces; this is display) */}
          <Card>
            <CardHeader>
              <CardTitle>Subscription</CardTitle>
            </CardHeader>
            <CardContent>
              {org?.entitlements ? (
                <>
                  <ul className="grid gap-2 sm:grid-cols-2">
                    {SERVICE_LABELS.map(([service, label]) => {
                      const active = org.entitlements?.[service] === true;
                      return (
                        <li
                          key={service}
                          className="flex items-center justify-between rounded-md border px-3 py-2"
                        >
                          <span className={active ? "text-sm" : "text-sm text-muted-foreground"}>
                            {label}
                          </span>
                          <Badge tone={active ? "emerald" : "slate"}>
                            {active ? "Active" : "Not included"}
                          </Badge>
                        </li>
                      );
                    })}
                  </ul>
                  <p className="mt-3 text-xs text-muted-foreground">
                    Contact Konnexa to change your subscription.
                  </p>
                </>
              ) : orgLoadFailed ? (
                <p className="text-sm text-muted-foreground">
                  Couldn&apos;t load your subscription — reload the page to retry.
                </p>
              ) : (
                <p className="text-sm text-muted-foreground">Loading subscription…</p>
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
                  {/* Select-all header — only shown to admins/owners when there are selectable members */}
                  {(currentUserRole === "owner" || currentUserRole === "admin") &&
                    staff.some((m) => m.role !== "owner" && m.status !== "inactive") && (
                      <div className="flex items-center gap-3 px-3 py-2 bg-muted/30">
                        <input
                          type="checkbox"
                          className="h-4 w-4 rounded border-gray-300"
                          checked={
                            selectedMembers.size > 0 &&
                            staff
                              .filter((m) => m.role !== "owner" && m.status !== "inactive")
                              .every((m) => selectedMembers.has(m.id))
                          }
                          onChange={(e) => {
                            const selectable = staff
                              .filter((m) => m.role !== "owner" && m.status !== "inactive")
                              .map((m) => m.id);
                            setSelectedMembers(e.target.checked ? new Set(selectable) : new Set());
                          }}
                          aria-label="Select all active members"
                        />
                        <span className="text-xs text-muted-foreground">Select all active members</span>
                      </div>
                    )}
                  {staff.map((member) => (
                    <div key={member.id} className="space-y-1.5 px-3 py-2">
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        {(currentUserRole === "owner" || currentUserRole === "admin") &&
                          member.role !== "owner" &&
                          member.status !== "inactive" && (
                            <input
                              type="checkbox"
                              className="h-4 w-4 shrink-0 rounded border-gray-300"
                              checked={selectedMembers.has(member.id)}
                              onChange={(e) => {
                                setSelectedMembers((prev) => {
                                  const next = new Set(prev);
                                  e.target.checked ? next.add(member.id) : next.delete(member.id);
                                  return next;
                                });
                              }}
                              aria-label={`Select ${member.full_name}`}
                            />
                          )}
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium">{member.full_name}</p>
                          <p className="truncate text-xs text-muted-foreground">{member.email}</p>
                        </div>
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
                        {member.status === "inactive" && (
                          <Badge tone="slate">inactive</Badge>
                        )}
                        {member.role !== "owner" &&
                          (currentUserRole === "owner" || currentUserRole === "admin") && (
                            <ActionMenu
                              aria-label={`Actions for ${member.full_name}`}
                              items={[
                                ...(currentUserRole === "owner"
                                  ? [
                                      {
                                        label: member.billing_access
                                          ? "Revoke billing access"
                                          : "Grant billing access",
                                        onClick: async () => {
                                          await fetch(`/api/staff/${member.id}`, {
                                            method: "PATCH",
                                            headers: { "Content-Type": "application/json" },
                                            body: JSON.stringify({
                                              billing_access: !member.billing_access,
                                            }),
                                          });
                                          void loadData();
                                        },
                                      },
                                    ]
                                  : []),
                                member.status === "inactive"
                                  ? {
                                      label: "Reactivate",
                                      onClick: () => void handleReactivate(member.id),
                                    }
                                  : {
                                      label: "Deactivate",
                                      variant: "warning" as const,
                                      onClick: () => setConfirmDeactivate(member),
                                    },
                              ]}
                            />
                          )}
                      </div>
                    </div>
                    {member.role !== "owner" &&
                      member.role !== "viewer" &&
                      member.status !== "inactive" && (
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                          <MemberSkillsEditor memberId={member.id} />
                          {teams.length > 0 && (
                            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                              Team:
                              <select
                                className="rounded border border-input bg-background px-1.5 py-0.5 text-xs focus:outline-none focus:ring-1 focus:ring-ring"
                                value={member.team_id ?? ""}
                                onChange={async (e) => {
                                  const team_id = e.target.value || null;
                                  const res = await fetch(`/api/members/${member.id}`, {
                                    method: "PATCH",
                                    headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify({ team_id }),
                                  });
                                  if (res.ok) {
                                    setStaff((prev) =>
                                      prev.map((m) => (m.id === member.id ? { ...m, team_id } : m))
                                    );
                                    toast.success("Team updated");
                                  } else {
                                    toast.error("Could not update team");
                                  }
                                }}
                              >
                                <option value="">No team</option>
                                {teams.map((t) => (
                                  <option key={t.id} value={t.id}>
                                    {t.name}
                                  </option>
                                ))}
                              </select>
                            </label>
                          )}
                        </div>
                      )}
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

              {/* CSV import */}
              {(currentUserRole === "owner" || currentUserRole === "admin") && (
                <div className="rounded-lg border bg-muted/30 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-medium">Import from CSV</p>
                    <button
                      type="button"
                      onClick={downloadCsvTemplate}
                      className="text-xs text-muted-foreground underline hover:text-foreground"
                    >
                      Download template
                    </button>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Upload a CSV with columns: <code className="font-mono">full_name, email, role</code>.
                    Valid roles: agent, supervisor, admin, viewer.
                  </p>
                  <input
                    type="file"
                    accept=".csv,text/csv"
                    onChange={handleCsvFile}
                    className="text-sm"
                  />
                  {csvError && (
                    <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{csvError}</p>
                  )}
                  {csvPreview && (() => {
                    const activeCount = staff.filter((m) => m.status !== "inactive").length;
                    const pendingCount = invites.filter((i) => !i.accepted_at).length;
                    const seatLimit = org?.seat_limit ?? 0;
                    const availableSeats = Math.max(0, seatLimit - activeCount - pendingCount);
                    const willExceed = csvPreview.length > availableSeats;
                    return (
                    <div className="space-y-2">
                      <p className="text-xs text-muted-foreground">{csvPreview.length} row{csvPreview.length !== 1 ? "s" : ""} ready to import</p>
                      {willExceed && (
                        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
                          <strong>Seat limit warning:</strong> You have {availableSeats} seat{availableSeats !== 1 ? "s" : ""} available but are importing {csvPreview.length} members.
                          The first {availableSeats} will be invited; the remaining {csvPreview.length - availableSeats} will fail.
                          Remove rows from the CSV or increase the seat limit before importing.
                        </div>
                      )}
                      <div className="max-h-48 overflow-y-auto rounded-lg border divide-y text-xs">
                        {csvPreview.map((row, i) => (
                          <div key={i} className="flex items-center gap-3 px-3 py-1.5">
                            <span className="flex-1 truncate font-medium">{row.full_name}</span>
                            <span className="truncate text-muted-foreground">{row.email}</span>
                            <span className="rounded-full bg-muted px-2 py-0.5">{row.role}</span>
                          </div>
                        ))}
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => void handleCsvImport()}
                        disabled={csvImporting}
                      >
                        {csvImporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}
                        {csvImporting ? "Importing…" : `Import ${csvPreview.length} member${csvPreview.length !== 1 ? "s" : ""}`}
                      </Button>
                    </div>
                    );
                  })()}
                  {csvResults && (
                    <div className="space-y-1">
                      <div className="max-h-48 overflow-y-auto rounded-lg border divide-y text-xs">
                        {csvResults.map((r, i) => (
                          <div key={i} className="flex items-center gap-3 px-3 py-1.5">
                            <span className={`shrink-0 font-medium ${r.success ? "text-emerald-600" : "text-rose-600"}`}>
                              {r.success ? "✓" : "✗"}
                            </span>
                            <span className="flex-1 truncate">{r.email}</span>
                            {r.error && <span className="text-muted-foreground truncate">{r.error}</span>}
                            {r.success && r.token && (
                              <button
                                type="button"
                                onClick={() => {
                                  void navigator.clipboard.writeText(`${window.location.origin}/invite?token=${r.token}`);
                                  toast.success("Invite link copied");
                                }}
                                className="shrink-0 text-muted-foreground hover:text-foreground underline"
                              >
                                Copy link
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                      <button
                        type="button"
                        onClick={() => setCsvResults(null)}
                        className="text-xs text-muted-foreground underline"
                      >
                        Clear results
                      </button>
                    </div>
                  )}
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

          <SSOCard />

          <ApiKeysCard />

          <WebhooksCard />

          <DataPrivacyCard />

          <TeamsCard onChanged={setTeams} />

          <CustomFieldsCard />

          <VoiceRoutingCard />

          <SlaCard />

          {/* Audit log */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ClipboardList className="h-4 w-4 text-primary" />
                  <CardTitle>Audit log</CardTitle>
                </div>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => window.location.assign("/api/audit-logs/export")}
                  >
                    Export CSV
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => void loadAuditLogs()} disabled={auditLoading}>
                    {auditLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : "Load"}
                  </Button>
                </div>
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
                        {num.status !== "inactive" &&
                          (currentUserRole === "owner" || currentUserRole === "admin") && (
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

              {/* Twilio webhook URLs intentionally NOT shown here: numbers
                  assigned through Konnexa are wired automatically, so the
                  URLs are staff plumbing — they live on the platform-admin
                  org page for manual provisioning (Customer Zero feedback). */}

              {/* Assign form — owner/admin only server-side (ID-39); don't
                  show agents a form that can only 403. */}
              {(currentUserRole === "owner" || currentUserRole === "admin") && (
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
              )}
            </CardContent>
          </Card>

          <LeadSourcesCard
            canManage={currentUserRole === "owner" || currentUserRole === "admin"}
          />

          <Card>
            <CardHeader>
              <CardTitle>Team access</CardTitle>
              <p className="text-sm text-muted-foreground">
                What agents can see. Supervisors, admins and owners always see everything.
              </p>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-medium">Inbox visibility for agents</p>
                  <p className="text-xs text-muted-foreground">
                    Shared: agents see the whole team inbox (recommended for small teams).
                    Personal: agents only see conversations assigned to them, plus unassigned
                    ones.
                  </p>
                </div>
                <select
                  className="rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
                  value={org?.inbox_visibility ?? "shared"}
                  disabled={accessSaving}
                  onChange={(e) => saveTeamAccess({ inbox_visibility: e.target.value })}
                >
                  <option value="shared">Shared team inbox</option>
                  <option value="personal">Personal (assigned only)</option>
                </select>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                <div>
                  <p className="text-sm font-medium">Unassigned tasks</p>
                  <p className="text-xs text-muted-foreground">
                    When on, agents see the unassigned task pool and can claim tasks for
                    themselves. When off, only tasks you assign to them.
                  </p>
                </div>
                <select
                  className="rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
                  value={org?.agents_claim_unassigned === false ? "off" : "on"}
                  disabled={accessSaving}
                  onChange={(e) =>
                    saveTeamAccess({ agents_claim_unassigned: e.target.value === "on" })
                  }
                >
                  <option value="on">Agents can see &amp; claim</option>
                  <option value="off">Managers assign everything</option>
                </select>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                <div>
                  <p className="text-sm font-medium">Require two-factor authentication</p>
                  <p className="text-xs text-muted-foreground">
                    When on, every member must set up an authenticator app. Existing members are
                    prompted to enrol at their next sign-in and can&rsquo;t turn it off.
                  </p>
                </div>
                <select
                  className="rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
                  value={org?.require_mfa ? "on" : "off"}
                  disabled={accessSaving}
                  onChange={(e) => saveTeamAccess({ require_mfa: e.target.value === "on" })}
                >
                  <option value="off">Optional (per member)</option>
                  <option value="on">Required for everyone</option>
                </select>
              </div>
            </CardContent>
          </Card>

          <ChangePasswordCard />
          <MfaCard />

          <AutoReplySettings />

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-primary" />
                <CardTitle>Notifications</CardTitle>
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">
                Browser alerts for incoming calls and new inbound messages are controlled by the
                bell icon in the top bar — enable it once per device. Advanced rules (task
                reminders, trigger workflows) are on the roadmap.
              </p>
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Bulk deactivate floating bar */}
      {selectedMembers.size > 0 && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 flex items-center gap-3 rounded-xl border bg-background px-4 py-3 shadow-xl">
          <span className="text-sm font-medium">
            {selectedMembers.size} member{selectedMembers.size !== 1 ? "s" : ""} selected
          </span>
          <Button
            size="sm"
            className="bg-amber-600 hover:bg-amber-700"
            onClick={() => setConfirmBulkDeactivate(true)}
          >
            Deactivate selected
          </Button>
          <Button variant="outline" size="sm" onClick={() => setSelectedMembers(new Set())}>
            Cancel
          </Button>
        </div>
      )}

      <ConfirmModal
        open={confirmBulkDeactivate}
        heading={`Deactivate ${selectedMembers.size} member${selectedMembers.size !== 1 ? "s" : ""}?`}
        body="They will lose access immediately. You can reactivate them individually from the member list."
        confirmLabel="Deactivate all"
        busyLabel="Deactivating…"
        variant="warning"
        onCancel={() => setConfirmBulkDeactivate(false)}
        onConfirm={() => void handleBulkDeactivate()}
        busy={bulkDeactivating}
      />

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
              {" "}will lose access immediately. You can re-invite them later if needed.
            </>
          ) : null
        }
        confirmLabel="Deactivate"
        busyLabel="Deactivating…"
        variant="warning"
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
