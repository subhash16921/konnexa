"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";

import InviteLinkBox from "../InviteLinkBox";
import OrgApprovalActions from "../OrgApprovalActions";
import ResendInviteAction from "../ResendInviteAction";
import { formatDateTime, paFetch } from "../../../pa-client";

interface OrgDetail {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  is_active: boolean;
  seat_limit: number;
  dlt_entity_id: string | null;
  recording_retention_days: number | null;
  approval_status: string;
  twilio_status: string;
  twilio_subaccount_sid: string | null;
  twilio_last_error: string | null;
  created_at: string;
  member_count: number;
  owner_email: string | null;
  owner_name: string | null;
  owner_activated: boolean;
}

interface Member {
  email: string;
  full_name: string;
  role: string;
  status: string;
  availability_status: string;
  joined_at: string;
}

interface Entitlement {
  service: string;
  granted: boolean;
  effective: boolean;
  effective_at: string | null;
  expires_at: string | null;
}

const SERVICE_LABELS: Record<string, string> = {
  "voice:inbound": "Voice · Inbound",
  "voice:outbound": "Voice · Outbound",
  "sms:inbound": "SMS · Inbound",
  "sms:outbound": "SMS · Outbound",
  "whatsapp:inbound": "WhatsApp · Inbound",
  "whatsapp:outbound": "WhatsApp · Outbound",
  ai_assist: "AI Assist",
};

interface UsagePeriod {
  messages: Record<string, { inbound: number; outbound: number }>;
  call_minutes: Record<string, number>;
  ai?: { stt_minutes: number; tokens: number; cost_inr: number };
}

interface OrgUsage {
  generated_at: string;
  active_seats: number;
  mtd: UsagePeriod;
  last_month: UsagePeriod;
}

const USAGE_CHANNELS = ["whatsapp", "sms", "voice"] as const;
const USAGE_CHANNEL_LABELS: Record<(typeof USAGE_CHANNELS)[number], string> = {
  whatsapp: "WhatsApp",
  sms: "SMS",
  voice: "Voice",
};

interface AuditEntry {
  id: string;
  actor_email: string;
  action: string;
  meta: Record<string, unknown> | null;
  created_at: string;
}

export default function OrgDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [org, setOrg] = useState<OrgDetail | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [entitlements, setEntitlements] = useState<Entitlement[] | null>(null);
  const [usage, setUsage] = useState<OrgUsage | null>(null);
  const [usageError, setUsageError] = useState(false);
  const [audit, setAudit] = useState<AuditEntry[] | null>(null);
  const [role, setRole] = useState("sales");
  const [notFound, setNotFound] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [edit, setEdit] = useState({ name: "", seat_limit: "10", timezone: "", is_active: true, dlt_entity_id: "", recording_retention_days: "" });
  const [webhookUrls, setWebhookUrls] = useState<{ sms: string; voice: string } | null>(null);

  useEffect(() => {
    fetch("/api/platform-admin/webhook-urls")
      .then((r) => (r.ok ? r.json() : null))
      .then(setWebhookUrls)
      .catch(() => setWebhookUrls(null));
  }, []);

  const load = useCallback(async () => {
    const res = await paFetch(`/api/platform-admin/orgs/${id}`);
    if (res.status === 404) {
      setNotFound(true);
      return;
    }
    if (!res.ok) return;
    const detail = (await res.json()) as OrgDetail;
    setOrg(detail);
    setEdit({
      name: detail.name,
      seat_limit: String(detail.seat_limit),
      timezone: detail.timezone,
      is_active: detail.is_active,
      dlt_entity_id: detail.dlt_entity_id ?? "",
      recording_retention_days: detail.recording_retention_days ? String(detail.recording_retention_days) : "",
    });
    const ents = await paFetch(`/api/platform-admin/orgs/${id}/entitlements`);
    if (ents.ok) setEntitlements((await ents.json()) as Entitlement[]);
    try {
      const u = await paFetch(`/api/platform-admin/orgs/${id}/usage`);
      if (u.ok) {
        setUsage((await u.json()) as OrgUsage);
        setUsageError(false);
      } else {
        setUsageError(true);
      }
    } catch {
      setUsageError(true);
    }
    const m = await paFetch(`/api/platform-admin/orgs/${id}/members`);
    if (m.ok) setMembers((await m.json()) as Member[]);
    const a = await paFetch(`/api/platform-admin/orgs/${id}/audit`);
    if (a.ok) setAudit((await a.json()) as AuditEntry[]);
    else setAudit(null); // sales: 403 — section hidden
  }, [id]);

  useEffect(() => {
    void load();
    void paFetch("/api/platform-admin/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me: { platform_role?: string } | null) => setRole(me?.platform_role ?? "sales"));
  }, [load]);

  async function retryProvisioning() {
    setBusy("retry");
    setError(null);
    const res = await paFetch(`/api/platform-admin/orgs/${id}/provision-retry`, { method: "POST" });
    if (!res.ok) {
      const data = (await res.json().catch(() => ({}))) as { detail?: string };
      setError(data.detail ?? "Retry failed");
    }
    await load();
    setBusy(null);
  }

  async function toggleEntitlement(service: string, granted: boolean) {
    setBusy(`ent:${service}`);
    setError(null);
    try {
      const res = await paFetch(`/api/platform-admin/orgs/${id}/entitlements`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ changes: { [service]: granted } }),
      });
      if (res.ok) {
        // The PATCH response is the fresh panel — apply it even if the reload below fails.
        setEntitlements((await res.json()) as Entitlement[]);
      } else {
        const data = (await res.json().catch(() => ({}))) as { detail?: unknown };
        setError(
          typeof data.detail === "string" ? data.detail : "Entitlement update failed",
        );
      }
      await load(); // refresh audit trail alongside
    } catch {
      setError("Entitlement update failed — check your connection");
    } finally {
      setBusy(null);
    }
  }

  async function saveEdit(e: React.FormEvent) {
    e.preventDefault();
    setBusy("edit");
    setError(null);
    const res = await paFetch(`/api/platform-admin/orgs/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: edit.name,
        seat_limit: parseInt(edit.seat_limit, 10),
        dlt_entity_id: edit.dlt_entity_id.trim() || null,
        recording_retention_days: edit.recording_retention_days
          ? parseInt(edit.recording_retention_days, 10)
          : null,
        timezone: edit.timezone,
        is_active: edit.is_active,
      }),
    });
    if (!res.ok) {
      const data = (await res.json().catch(() => ({}))) as { detail?: string };
      setError(data.detail ?? "Update failed");
    } else {
      setEditing(false);
    }
    await load();
    setBusy(null);
  }

  if (notFound) {
    return (
      <div className="pa-page">
        <p className="pa-loading">Organisation not found.</p>
        <Link href="/platform-admin/orgs" className="pa-back">← Back to organisations</Link>
        <style>{styles}</style>
      </div>
    );
  }
  if (!org) {
    return (
      <div className="pa-page">
        <p className="pa-loading">Loading…</p>
        <style>{styles}</style>
      </div>
    );
  }

  const isAdmin = role === "platform_admin";

  return (
    <div className="pa-page">
      <Link href="/platform-admin/orgs" className="pa-back">← Organisations</Link>

      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">
            {org.name}
            {!org.is_active && <span className="pa-pill pa-pill-inactive" style={{ marginLeft: 10, verticalAlign: "middle" }}>Inactive</span>}
          </h1>
          <p className="pa-page-sub pa-mono">{org.slug} · created {formatDateTime(org.created_at)}</p>
        </div>
        {isAdmin && (
          <button className="pa-btn-secondary" onClick={() => setEditing(!editing)}>
            {editing ? "Cancel" : "Edit"}
          </button>
        )}
      </div>

      {error && <div className="pa-error">{error}</div>}

      {editing && (
        <form onSubmit={saveEdit} className="pa-card pa-edit-form">
          <div className="pa-field-row">
            <div className="pa-field">
              <label htmlFor="ed-name">Name</label>
              <input id="ed-name" value={edit.name} maxLength={180} onChange={(e) => setEdit({ ...edit, name: e.target.value })} required />
            </div>
            <div className="pa-field">
              <label htmlFor="ed-seats">Seat limit</label>
              <input id="ed-seats" type="number" min={1} max={1000} value={edit.seat_limit} onChange={(e) => setEdit({ ...edit, seat_limit: e.target.value })} required />
            </div>
          </div>
          <div className="pa-field-row">
            <div className="pa-field">
              <label htmlFor="ed-tz">Timezone</label>
              <input id="ed-tz" value={edit.timezone} maxLength={80} onChange={(e) => setEdit({ ...edit, timezone: e.target.value })} required />
            </div>
            <div className="pa-field">
              <label htmlFor="ed-dlt">DLT entity ID</label>
              <input id="ed-dlt" value={edit.dlt_entity_id} maxLength={40} placeholder="India DLT principal entity" onChange={(e) => setEdit({ ...edit, dlt_entity_id: e.target.value })} />
            </div>
            <div className="pa-field">
              <label htmlFor="ed-retention">Recording retention (days)</label>
              <input id="ed-retention" type="number" min={7} max={3650} value={edit.recording_retention_days} placeholder="Platform default (365)" onChange={(e) => setEdit({ ...edit, recording_retention_days: e.target.value })} />
            </div>
            <div className="pa-field pa-field-checkbox">
              <label htmlFor="ed-active">
                <input id="ed-active" type="checkbox" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} /> Org active
              </label>
            </div>
          </div>
          <div>
            <button type="submit" className="pa-btn-primary" disabled={busy === "edit"}>
              {busy === "edit" ? "Saving…" : "Save changes"}
            </button>
          </div>
        </form>
      )}

      <div className="pa-grid">
        <div className="pa-card">
          <h3>Status</h3>
          <dl>
            <div><dt>Approval</dt><dd><span className={`pa-pill ${org.approval_status === "approved" ? "pa-pill-active" : org.approval_status === "rejected" ? "pa-pill-rejected" : "pa-pill-pending"}`}>{org.approval_status}</span></dd></div>
            <div><dt>Twilio</dt><dd><span className={`pa-pill ${org.twilio_status === "active" ? "pa-pill-active" : org.twilio_status === "failed" ? "pa-pill-rejected" : "pa-pill-pending"}`}>{org.twilio_status}</span></dd></div>
            {org.twilio_subaccount_sid && (
              <div><dt>Subaccount</dt><dd className="pa-mono">{org.twilio_subaccount_sid}</dd></div>
            )}
            <div><dt>Seats</dt><dd>{org.member_count} / {org.seat_limit}</dd></div>
            <div><dt>Timezone</dt><dd>{org.timezone}</dd></div>
            <div><dt>DLT entity</dt><dd>{org.dlt_entity_id ? <span className="pa-mono">{org.dlt_entity_id}</span> : "—"}</dd></div>
            <div><dt>Recording retention</dt><dd>{org.recording_retention_days ? `${org.recording_retention_days} days` : "365 days (default)"}</dd></div>
          </dl>

          {org.twilio_last_error && (
            <div className="pa-provision-error">
              <strong>Last provisioning error:</strong> {org.twilio_last_error}
            </div>
          )}

          {/* India onboarding runbooks (Story 4.2, FR-13) — served in-console;
              staff never need repo access. */}
          <div style={{ marginTop: "0.75rem", fontSize: "0.8rem" }}>
            <strong>Onboarding runbooks:</strong>{" "}
            {[
              ["DLT (SMS)", "dlt-runbook"],
              ["WhatsApp sender", "whatsapp-sender-runbook"],
              ["India numbers", "number-procurement-india"],
            ].map(([label, slug], i) => (
              <span key={slug}>
                {i > 0 && " · "}
                <a href={`/platform-admin/runbooks/${slug}`}>{label}</a>
              </span>
            ))}
          </div>

          {/* Twilio webhook URLs — for manually provisioned numbers (numbers
              assigned in-app are wired automatically). Deliberately staff-only:
              moved off tenant Settings (Customer Zero feedback). */}
          {webhookUrls && (
            <div style={{ marginTop: "0.75rem", fontSize: "0.8rem" }}>
              <strong>Twilio webhook URLs</strong> (manual number setup):
              <div className="pa-mono" style={{ marginTop: "0.25rem" }}>
                SMS/WhatsApp: {webhookUrls.sms}
              </div>
              <div className="pa-mono">Voice: {webhookUrls.voice}</div>
            </div>
          )}

          <div className="pa-card-actions">
            {org.approval_status === "pending" && isAdmin && (
              <OrgApprovalActions orgId={org.id} orgName={org.name} ownerEmail={org.owner_email} />
            )}
            {/* "provisioning" is included deliberately: a worker outage strands
                orgs in that state with no error row, and without the button the
                only recovery is hand-editing the DB. The API endpoint already
                accepts retries for any non-active status. */}
            {isAdmin &&
              org.approval_status === "approved" &&
              (org.twilio_status === "failed" ||
                org.twilio_status === "unprovisioned" ||
                org.twilio_status === "provisioning") && (
                <button className="pa-btn-secondary" disabled={busy === "retry"} onClick={() => void retryProvisioning()}>
                  {busy === "retry" ? "Retrying…" : "Retry Twilio provisioning"}
                </button>
              )}
          </div>
        </div>

        <div className="pa-card">
          <h3>Owner</h3>
          <dl>
            <div><dt>Name</dt><dd>{org.owner_name ?? "—"}</dd></div>
            <div><dt>Email</dt><dd className="pa-mono">{org.owner_email ?? "—"}</dd></div>
            <div>
              <dt>Account</dt>
              <dd>
                {org.owner_activated ? (
                  <span className="pa-pill pa-pill-active">Activated</span>
                ) : (
                  <span className="pa-pill pa-pill-pending">Awaiting set-password</span>
                )}
              </dd>
            </div>
          </dl>
          {org.approval_status === "approved" && !org.owner_activated && (
            <div className="pa-card-actions">
              <ResendInviteAction orgId={org.id} ownerEmail={org.owner_email} />
            </div>
          )}
        </div>
      </div>

      {entitlements !== null && (
        <div className="pa-section">
          <h3 className="pa-section-title">
            Entitlements
            <span className="pa-ent-seats">Seats: {org.member_count} / {org.seat_limit} (change via Edit)</span>
          </h3>
          <div className="pa-table-wrap">
            <table className="pa-table">
              <thead>
                <tr>
                  <th>Service</th>
                  <th>Status</th>
                  <th>Effective</th>
                  <th>Expires</th>
                  {isAdmin && <th />}
                </tr>
              </thead>
              <tbody>
                {entitlements.map((ent) => (
                  <tr key={ent.service}>
                    <td className="pa-td-name">{SERVICE_LABELS[ent.service] ?? ent.service}</td>
                    <td>
                      {ent.effective ? (
                        ent.expires_at ? (
                          <span className="pa-pill pa-pill-pending">Trial</span>
                        ) : (
                          <span className="pa-pill pa-pill-active">Active</span>
                        )
                      ) : ent.granted ? (
                        ent.effective_at && new Date(ent.effective_at) > new Date() ? (
                          <span className="pa-pill pa-pill-pending">Scheduled</span>
                        ) : (
                          <span className="pa-pill pa-pill-rejected">Expired</span>
                        )
                      ) : (
                        <span className="pa-pill pa-pill-inactive">Off</span>
                      )}
                    </td>
                    <td className="pa-td-dim">{ent.effective_at ? formatDateTime(ent.effective_at) : "—"}</td>
                    <td className="pa-td-dim">{ent.expires_at ? formatDateTime(ent.expires_at) : "—"}</td>
                    {isAdmin && (
                      <td className="pa-ent-action">
                        {ent.granted && ent.effective ? (
                          <button
                            className="pa-btn-secondary pa-btn-sm"
                            disabled={busy !== null}
                            onClick={() => void toggleEntitlement(ent.service, false)}
                          >
                            {busy === `ent:${ent.service}` ? "Saving…" : "Revoke"}
                          </button>
                        ) : (
                          <button
                            className="pa-btn-primary pa-btn-sm"
                            disabled={busy !== null}
                            onClick={() => void toggleEntitlement(ent.service, true)}
                          >
                            {busy === `ent:${ent.service}` ? "Saving…" : "Grant"}
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="pa-section">
        <h3 className="pa-section-title">
          Usage
          <span className="pa-ent-seats">for invoicing — UTC months</span>
        </h3>
        {usage ? (
          <div className="pa-table-wrap">
            <table className="pa-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Month to date</th>
                  <th>Last month</th>
                </tr>
              </thead>
              <tbody>
                {USAGE_CHANNELS.filter(
                  (channel) =>
                    channel !== "voice" ||
                    Object.values(usage.mtd.messages[channel] ?? {}).some((n) => n > 0) ||
                    Object.values(usage.last_month.messages[channel] ?? {}).some((n) => n > 0),
                ).flatMap((channel) =>
                  (["outbound", "inbound"] as const).map((direction) => (
                    <tr key={`${channel}-${direction}`}>
                      <td className="pa-td-name">
                        {USAGE_CHANNEL_LABELS[channel]} messages · {direction}
                      </td>
                      <td>{usage.mtd.messages[channel]?.[direction] ?? 0}</td>
                      <td>{usage.last_month.messages[channel]?.[direction] ?? 0}</td>
                    </tr>
                  )),
                )}
                <tr>
                  <td className="pa-td-name">Call minutes · outbound</td>
                  <td>{usage.mtd.call_minutes.outbound ?? 0}</td>
                  <td>{usage.last_month.call_minutes.outbound ?? 0}</td>
                </tr>
                <tr>
                  <td className="pa-td-name">Call minutes · inbound</td>
                  <td>{usage.mtd.call_minutes.inbound ?? 0}</td>
                  <td>{usage.last_month.call_minutes.inbound ?? 0}</td>
                </tr>
                {(() => {
                  // Optional-chain with zero defaults: an old API build during a
                  // deploy window may serve a payload without `ai` — the panel
                  // must degrade, not white-screen.
                  const aiMtd = usage.mtd.ai ?? { stt_minutes: 0, tokens: 0, cost_inr: 0 };
                  const aiLast = usage.last_month.ai ?? { stt_minutes: 0, tokens: 0, cost_inr: 0 };
                  const hasAi = [aiMtd, aiLast].some(
                    // cost included: a failed run can carry STT cost with zero
                    // tokens and unknown duration — spend must never hide.
                    (p) => p.tokens > 0 || p.stt_minutes > 0 || p.cost_inr > 0,
                  );
                  if (!hasAi) return null;
                  return (
                    <>
                      <tr>
                        <td className="pa-td-name">AI · STT minutes</td>
                        <td>{aiMtd.stt_minutes}</td>
                        <td>{aiLast.stt_minutes}</td>
                      </tr>
                      <tr>
                        <td className="pa-td-name">AI · tokens</td>
                        <td>{aiMtd.tokens.toLocaleString()}</td>
                        <td>{aiLast.tokens.toLocaleString()}</td>
                      </tr>
                      <tr>
                        <td className="pa-td-name">AI · est. cost (₹)</td>
                        <td>{aiMtd.cost_inr.toFixed(2)}</td>
                        <td>{aiLast.cost_inr.toFixed(2)}</td>
                      </tr>
                    </>
                  );
                })()}
                <tr>
                  <td className="pa-td-name">Active seats</td>
                  <td colSpan={2}>{usage.active_seats}</td>
                </tr>
              </tbody>
            </table>
          </div>
        ) : usageError ? (
          <p className="pa-loading">Couldn&apos;t load usage — try Refresh.</p>
        ) : (
          <p className="pa-loading">Loading usage…</p>
        )}
        {/* refresh failure must stay visible even when a stale table is rendered */}
        {usage && usageError && (
          <p className="pa-usage-error">Refresh failed — the numbers above may be stale.</p>
        )}
        <div className="pa-usage-footer">
          {usage && (
            <span className="pa-usage-asof">as of {formatDateTime(usage.generated_at)}</span>
          )}
          <button
            className="pa-btn-secondary pa-btn-sm"
            disabled={busy !== null}
            onClick={() => {
              void (async () => {
                setBusy("usage");
                setUsageError(false);
                try {
                  const u = await paFetch(`/api/platform-admin/orgs/${id}/usage?refresh=true`);
                  if (u.ok) setUsage((await u.json()) as OrgUsage);
                  else setUsageError(true);
                } catch {
                  setUsageError(true);
                } finally {
                  setBusy(null);
                }
              })();
            }}
          >
            {busy === "usage" ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </div>

      <div className="pa-section">
        <h3 className="pa-section-title">Members ({members.length})</h3>
        <div className="pa-table-wrap">
          <table className="pa-table">
            <thead>
              <tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Joined</th></tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.email}>
                  <td className="pa-td-name">{m.full_name}</td>
                  <td className="pa-mono">{m.email}</td>
                  <td>{m.role}</td>
                  <td>
                    <span className={`pa-pill ${m.status === "active" ? "pa-pill-active" : "pa-pill-inactive"}`}>{m.status}</span>
                  </td>
                  <td className="pa-td-dim">{formatDateTime(m.joined_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {audit !== null && (
        <div className="pa-section">
          <h3 className="pa-section-title">Audit trail</h3>
          {audit.length === 0 ? (
            <p className="pa-loading">No events recorded.</p>
          ) : (
            <ul className="pa-audit-list">
              {audit.map((a) => (
                <li key={a.id}>
                  <span className="pa-audit-action">{a.action}</span>
                  <span className="pa-audit-actor">{a.actor_email}</span>
                  <span className="pa-audit-time">{formatDateTime(a.created_at)}</span>
                  {a.meta && Object.keys(a.meta).length > 0 && (
                    <span className="pa-audit-meta pa-mono">{JSON.stringify(a.meta)}</span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <style>{styles}</style>
    </div>
  );
}

const styles = `
  .pa-page { max-width: 920px; }
  .pa-back { display: inline-block; color: #6b7280; font-size: 12px; text-decoration: none; margin-bottom: 12px; }
  .pa-back:hover { color: #d1d5db; }
  .pa-page-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 20px; gap: 16px; }
  .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
  .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
  .pa-mono { font-family: ui-monospace, Menlo, monospace; font-size: 12px; }
  .pa-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px; }
  @media (max-width: 720px) { .pa-grid { grid-template-columns: 1fr; } }
  .pa-card { background: #141720; border: 1px solid #1c2038; border-radius: 10px; padding: 18px 20px; }
  .pa-card h3 { font-size: 12px; font-weight: 600; color: #9ca3af; letter-spacing: 0.04em; text-transform: uppercase; margin: 0 0 14px; }
  .pa-card dl { margin: 0; display: flex; flex-direction: column; gap: 10px; }
  .pa-card dl div { display: flex; gap: 12px; align-items: baseline; }
  .pa-card dt { font-size: 12px; color: #6b7280; min-width: 92px; flex-shrink: 0; }
  .pa-card dd { font-size: 13px; color: #d1d5db; margin: 0; word-break: break-all; }
  .pa-card-actions { margin-top: 16px; display: flex; flex-direction: column; gap: 10px; }
  .pa-provision-error { margin-top: 14px; background: rgba(239,68,68,0.08); border: 1px solid rgba(239,68,68,0.25); border-radius: 6px; padding: 10px 12px; font-size: 12px; color: #f87171; word-break: break-word; }
  .pa-provision-error strong { color: #ef4444; }
  .pa-edit-form { margin-bottom: 20px; display: flex; flex-direction: column; gap: 14px; }
  .pa-field-row { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .pa-field { display: flex; flex-direction: column; gap: 6px; }
  .pa-field label { font-size: 12px; font-weight: 500; color: #9ca3af; }
  .pa-field-checkbox { justify-content: flex-end; }
  .pa-field-checkbox label { display: flex; align-items: center; gap: 7px; color: #d1d5db; cursor: pointer; }
  .pa-field input:not([type="checkbox"]) { background: #0a0c14; border: 1px solid #2d3148; border-radius: 7px; padding: 9px 12px; font-size: 13px; color: #f1f2f6; outline: none; width: 100%; transition: border-color 0.15s; }
  .pa-field input:focus { border-color: #4f72f8; }
  .pa-section { margin-bottom: 24px; }
  .pa-section-title { font-size: 12px; font-weight: 600; color: #9ca3af; letter-spacing: 0.04em; text-transform: uppercase; margin: 0 0 10px; }
  .pa-table-wrap { overflow-x: auto; border: 1px solid #1c2038; border-radius: 10px; }
  .pa-table { width: 100%; border-collapse: collapse; font-size: 13px; }
  .pa-table thead tr { border-bottom: 1px solid #1c2038; }
  .pa-table th { text-align: left; padding: 10px 16px; font-size: 11px; font-weight: 500; color: #6b7280; letter-spacing: 0.04em; text-transform: uppercase; background: #0d0f1a; white-space: nowrap; }
  .pa-table td { padding: 11px 16px; color: #d1d5db; border-bottom: 1px solid #141720; vertical-align: middle; }
  .pa-table tbody tr:last-child td { border-bottom: none; }
  .pa-td-name { color: #f1f2f6; }
  .pa-td-dim { color: #6b7280; font-size: 12px; white-space: nowrap; }
  .pa-pill { display: inline-block; padding: 2px 8px; border-radius: 20px; font-size: 11px; font-weight: 500; }
  .pa-pill-active { background: rgba(16,185,129,0.12); color: #10b981; }
  .pa-pill-inactive { background: rgba(107,114,128,0.15); color: #6b7280; }
  .pa-pill-pending { background: rgba(245,158,11,0.12); color: #f59e0b; }
  .pa-pill-rejected { background: rgba(239,68,68,0.12); color: #ef4444; }
  .pa-audit-list { list-style: none; margin: 0; padding: 0; border: 1px solid #1c2038; border-radius: 10px; overflow: hidden; }
  .pa-audit-list li { display: flex; gap: 12px; align-items: baseline; padding: 10px 16px; border-bottom: 1px solid #141720; font-size: 12px; flex-wrap: wrap; background: #101320; }
  .pa-audit-list li:last-child { border-bottom: none; }
  .pa-audit-action { color: #4f72f8; font-weight: 600; min-width: 140px; }
  .pa-audit-actor { color: #d1d5db; }
  .pa-audit-time { color: #6b7280; margin-left: auto; white-space: nowrap; }
  .pa-audit-meta { color: #4b5563; width: 100%; word-break: break-all; }
  .pa-ent-seats { float: right; font-weight: 400; text-transform: none; letter-spacing: 0; color: #6b7280; }
  .pa-usage-footer { margin-top: 10px; display: flex; align-items: center; gap: 12px; }
  .pa-usage-asof { font-size: 11px; color: #6b7280; }
  .pa-usage-error { margin-top: 8px; font-size: 12px; color: #f59e0b; }
  .pa-ent-action { text-align: right; white-space: nowrap; }
  .pa-btn-sm { padding: 5px 12px; font-size: 12px; }
  .pa-loading { color: #6b7280; font-size: 13px; padding: 12px 0; }
  .pa-error { background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.25); border-radius: 6px; padding: 9px 12px; font-size: 13px; color: #f87171; margin-bottom: 16px; }
  .pa-btn-primary { background: #4f72f8; color: #fff; border: none; border-radius: 7px; padding: 9px 16px; font-size: 13px; font-weight: 500; cursor: pointer; transition: background 0.15s, opacity 0.15s; }
  .pa-btn-primary:hover:not(:disabled) { background: #3d5ee0; }
  .pa-btn-primary:disabled { opacity: 0.55; cursor: not-allowed; }
  .pa-btn-secondary { background: transparent; color: #9ca3af; border: 1px solid #2d3148; border-radius: 7px; padding: 8px 14px; font-size: 13px; font-weight: 500; cursor: pointer; transition: color 0.12s, border-color 0.12s; }
  .pa-btn-secondary:hover:not(:disabled) { color: #d1d5db; border-color: #4b5563; }
  .pa-btn-secondary:disabled { opacity: 0.55; cursor: not-allowed; }
`;
