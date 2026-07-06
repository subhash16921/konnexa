"use client";

import { useCallback, useEffect, useState } from "react";

import InviteLinkBox from "../orgs/InviteLinkBox";
import { paFetch } from "../../pa-client";

interface PlatformUser {
  id: string;
  email: string;
  full_name: string;
  platform_role: string;
  is_active: boolean;
  password_set: boolean;
}

type FormState = {
  email: string;
  full_name: string;
  platform_role: "platform_admin" | "sales";
  send_email: boolean;
};

const INITIAL_FORM: FormState = {
  email: "",
  full_name: "",
  platform_role: "sales",
  send_email: true,
};

export default function TeamPage() {
  const [users, setUsers] = useState<PlatformUser[]>([]);
  const [meId, setMeId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<FormState>(INITIAL_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [formLoading, setFormLoading] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState<string | null>(null);
  const [rowError, setRowError] = useState<string | null>(null);
  const [rowBusy, setRowBusy] = useState<string | null>(null);
  const [rowInvite, setRowInvite] = useState<{ id: string; url: string } | null>(null);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    const res = await paFetch("/api/platform-admin/users");
    if (res.status === 403) {
      setForbidden(true);
      return;
    }
    if (res.ok) setUsers((await res.json()) as PlatformUser[]);
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadUsers();
    void paFetch("/api/platform-admin/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me: { id?: string } | null) => setMeId(me?.id ?? null));
  }, [loadUsers]);

  function setField(field: keyof FormState, value: string | boolean) {
    setForm((f) => ({ ...f, [field]: value }));
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    setFormLoading(true);
    try {
      const res = await paFetch("/api/platform-admin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(form),
      });
      const data = (await res.json()) as {
        detail?: string;
        invite_url?: string;
        email_sent?: boolean;
        user?: { email: string };
      };
      if (!res.ok) {
        setFormError(data.detail ?? "Failed to create user");
        return;
      }
      setShowForm(false);
      setForm(INITIAL_FORM);
      setInviteUrl(data.invite_url ?? null);
      setInviteEmail(data.user?.email ?? null);
      await loadUsers();
    } catch {
      setFormError("Could not reach server");
    } finally {
      setFormLoading(false);
    }
  }

  async function patchUser(id: string, body: Record<string, unknown>) {
    setRowBusy(id);
    setRowError(null);
    try {
      const res = await paFetch(`/api/platform-admin/users/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const data = (await res.json().catch(() => ({}))) as { detail?: string };
        setRowError(data.detail ?? "Update failed");
        return;
      }
      await loadUsers();
    } catch {
      setRowError("Could not reach server");
    } finally {
      setRowBusy(null);
    }
  }

  async function resendInvite(id: string) {
    setRowBusy(id);
    setRowError(null);
    try {
      const res = await paFetch(`/api/platform-admin/users/${id}/resend-invite`, {
        method: "POST",
      });
      const data = (await res.json().catch(() => ({}))) as { detail?: string; invite_url?: string };
      if (!res.ok) {
        setRowError(data.detail ?? "Resend failed");
        return;
      }
      setRowInvite({ id, url: data.invite_url ?? "" });
    } catch {
      setRowError("Could not reach server");
    } finally {
      setRowBusy(null);
    }
  }

  if (forbidden) {
    return (
      <div className="pa-page">
        <div className="pa-forbidden">This section requires platform_admin role.</div>
        <style>{styles}</style>
      </div>
    );
  }

  return (
    <div className="pa-page">
      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">Platform team</h1>
          <p className="pa-page-sub">
            Internal staff who can access this portal. New members set their own password via a
            single-use invite link.
          </p>
        </div>
        <button className="pa-btn-primary" onClick={() => setShowForm(!showForm)}>
          {showForm ? "Cancel" : "Add member"}
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleCreate} className="pa-add-form">
          <h3 className="pa-add-title">Invite team member</h3>
          <div className="pa-fields">
            <div className="pa-field-row">
              <div className="pa-field">
                <label htmlFor="tm-name">Full name</label>
                <input
                  id="tm-name"
                  value={form.full_name}
                  onChange={(e) => setField("full_name", e.target.value)}
                  required
                  maxLength={180}
                  placeholder="Priya Sharma"
                />
              </div>
              <div className="pa-field">
                <label htmlFor="tm-email">Email</label>
                <input
                  id="tm-email"
                  type="email"
                  value={form.email}
                  onChange={(e) => setField("email", e.target.value)}
                  required
                  placeholder="priya@getkonnexa.com"
                />
              </div>
            </div>
            <div className="pa-field-row">
              <div className="pa-field">
                <label htmlFor="tm-role">Role</label>
                <select
                  id="tm-role"
                  value={form.platform_role}
                  onChange={(e) =>
                    setField("platform_role", e.target.value as FormState["platform_role"])
                  }
                >
                  <option value="sales">Sales — can create orgs only</option>
                  <option value="platform_admin">Platform Admin — full access</option>
                </select>
              </div>
              <div className="pa-field pa-field-checkbox">
                <label htmlFor="tm-send">
                  <input
                    id="tm-send"
                    type="checkbox"
                    checked={form.send_email}
                    onChange={(e) => setField("send_email", e.target.checked)}
                  />{" "}
                  Send invitation email
                </label>
              </div>
            </div>
          </div>
          {formError && <div className="pa-error">{formError}</div>}
          <div className="pa-add-footer">
            <button type="submit" className="pa-btn-primary" disabled={formLoading}>
              {formLoading ? "Inviting…" : "Send invite"}
            </button>
          </div>
        </form>
      )}

      {inviteUrl && (
        <div className="pa-invite-banner">
          <span>
            ✓ Invite created for <strong>{inviteEmail}</strong> — share the link if the email
            doesn&apos;t arrive:
          </span>
          <InviteLinkBox url={inviteUrl} />
        </div>
      )}

      {rowError && <div className="pa-error" style={{ marginBottom: 12 }}>{rowError}</div>}

      {loading ? (
        <div className="pa-loading">Loading…</div>
      ) : (
        <div className="pa-table-wrap">
          <table className="pa-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isSelf = u.id === meId;
                return (
                  <tr key={u.id}>
                    <td className="pa-td-name">
                      {u.full_name}
                      {isSelf && <span className="pa-you"> (you)</span>}
                    </td>
                    <td className="pa-td-mono">{u.email}</td>
                    <td>
                      {isSelf ? (
                        <span className={`pa-role-pill ${u.platform_role === "platform_admin" ? "pa-role-admin" : "pa-role-sales"}`}>
                          {u.platform_role === "platform_admin" ? "Admin" : "Sales"}
                        </span>
                      ) : (
                        <select
                          className="pa-role-select"
                          value={u.platform_role}
                          disabled={rowBusy === u.id}
                          onChange={(e) => void patchUser(u.id, { platform_role: e.target.value })}
                          aria-label={`Role for ${u.email}`}
                        >
                          <option value="sales">Sales</option>
                          <option value="platform_admin">Admin</option>
                        </select>
                      )}
                    </td>
                    <td>
                      {!u.password_set ? (
                        <span className="pa-pill pa-pill-pending">Invited</span>
                      ) : u.is_active ? (
                        <span className="pa-pill pa-pill-active">Active</span>
                      ) : (
                        <span className="pa-pill pa-pill-inactive">Inactive</span>
                      )}
                    </td>
                    <td>
                      <div className="pa-row-actions">
                        {!u.password_set && (
                          <button
                            className="pa-btn-ghost"
                            disabled={rowBusy === u.id}
                            onClick={() => void resendInvite(u.id)}
                          >
                            Resend invite
                          </button>
                        )}
                        {!isSelf &&
                          (u.is_active ? (
                            <button
                              className="pa-btn-danger"
                              disabled={rowBusy === u.id}
                              onClick={() => {
                                if (confirm(`Deactivate ${u.email}? They lose portal access immediately.`))
                                  void patchUser(u.id, { is_active: false });
                              }}
                            >
                              Deactivate
                            </button>
                          ) : (
                            <button
                              className="pa-btn-ghost"
                              disabled={rowBusy === u.id}
                              onClick={() => void patchUser(u.id, { is_active: true })}
                            >
                              Reactivate
                            </button>
                          ))}
                      </div>
                      {rowInvite?.id === u.id && (
                        <div style={{ marginTop: 6, maxWidth: 340 }}>
                          <InviteLinkBox url={rowInvite.url} />
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <style>{styles}</style>
    </div>
  );
}

const styles = `
  .pa-page { max-width: 860px; }
  .pa-page-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 24px; gap: 16px; }
  .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
  .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
  .pa-btn-primary { background: #4f72f8; color: #fff; border: none; border-radius: 7px; padding: 9px 16px; font-size: 13px; font-weight: 500; cursor: pointer; white-space: nowrap; transition: background 0.15s, opacity 0.15s; }
  .pa-btn-primary:hover:not(:disabled) { background: #3d5ee0; }
  .pa-btn-primary:disabled { opacity: 0.55; cursor: not-allowed; }
  .pa-btn-ghost { background: transparent; color: #4f72f8; border: 1px solid rgba(79,114,248,0.4); border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 500; cursor: pointer; white-space: nowrap; }
  .pa-btn-ghost:disabled { opacity: 0.5; cursor: not-allowed; }
  .pa-btn-danger { background: transparent; color: #ef4444; border: 1px solid rgba(239,68,68,0.35); border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 500; cursor: pointer; white-space: nowrap; }
  .pa-btn-danger:disabled { opacity: 0.5; cursor: not-allowed; }
  .pa-row-actions { display: flex; gap: 6px; }
  .pa-you { color: #6b7280; font-size: 11px; font-weight: 400; }
  .pa-add-form { background: #141720; border: 1px solid #1c2038; border-radius: 10px; padding: 20px 24px; margin-bottom: 24px; }
  .pa-add-title { font-size: 13px; font-weight: 600; color: #9ca3af; letter-spacing: 0.04em; text-transform: uppercase; margin: 0 0 16px; }
  .pa-fields { display: flex; flex-direction: column; gap: 14px; }
  .pa-field-row { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .pa-field { display: flex; flex-direction: column; gap: 6px; }
  .pa-field label { font-size: 12px; font-weight: 500; color: #9ca3af; }
  .pa-field-checkbox { justify-content: flex-end; }
  .pa-field-checkbox label { display: flex; align-items: center; gap: 7px; color: #d1d5db; cursor: pointer; }
  .pa-field input[type="text"], .pa-field input[type="email"], .pa-field input:not([type]), .pa-field select { background: #0a0c14; border: 1px solid #2d3148; border-radius: 7px; padding: 9px 12px; font-size: 13px; color: #f1f2f6; outline: none; width: 100%; transition: border-color 0.15s; -webkit-appearance: none; }
  .pa-field input:focus, .pa-field select:focus { border-color: #4f72f8; }
  .pa-error { margin-top: 12px; background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.25); border-radius: 6px; padding: 8px 12px; font-size: 13px; color: #f87171; }
  .pa-invite-banner { background: rgba(16,185,129,0.08); border: 1px solid rgba(16,185,129,0.25); border-radius: 8px; padding: 12px 14px; margin-bottom: 20px; font-size: 13px; color: #34d399; display: flex; flex-direction: column; gap: 8px; }
  .pa-invite-banner strong { color: #f1f2f6; }
  .pa-add-footer { margin-top: 16px; }
  .pa-loading { color: #6b7280; font-size: 13px; padding: 24px 0; }
  .pa-forbidden { color: #f87171; font-size: 13px; padding: 24px 0; }
  .pa-table-wrap { overflow-x: auto; border: 1px solid #1c2038; border-radius: 10px; }
  .pa-table { width: 100%; border-collapse: collapse; font-size: 13px; }
  .pa-table thead tr { border-bottom: 1px solid #1c2038; }
  .pa-table th { text-align: left; padding: 11px 16px; font-size: 11px; font-weight: 500; color: #6b7280; letter-spacing: 0.04em; text-transform: uppercase; background: #0d0f1a; }
  .pa-table td { padding: 13px 16px; color: #d1d5db; border-bottom: 1px solid #141720; vertical-align: middle; }
  .pa-table tbody tr:last-child td { border-bottom: none; }
  .pa-table tbody tr:hover td { background: #141720; }
  .pa-td-name { color: #f1f2f6; font-weight: 450; }
  .pa-td-mono { font-family: ui-monospace, Menlo, monospace; font-size: 12px; color: #9ca3af; }
  .pa-role-pill { display: inline-block; padding: 2px 8px; border-radius: 20px; font-size: 11px; font-weight: 500; }
  .pa-role-admin { background: rgba(79,114,248,0.15); color: #818cf8; }
  .pa-role-sales { background: rgba(245,158,11,0.12); color: #fbbf24; }
  .pa-role-select { background: #0a0c14; border: 1px solid #2d3148; border-radius: 6px; padding: 4px 8px; font-size: 12px; color: #f1f2f6; }
  .pa-pill { display: inline-block; padding: 2px 8px; border-radius: 20px; font-size: 11px; font-weight: 500; }
  .pa-pill-active { background: rgba(16,185,129,0.12); color: #10b981; }
  .pa-pill-inactive { background: rgba(107,114,128,0.15); color: #6b7280; }
  .pa-pill-pending { background: rgba(245,158,11,0.12); color: #f59e0b; }
`;
