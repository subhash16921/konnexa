"use client";

import { useEffect, useState } from "react";

interface PlatformUser {
  id: string;
  email: string;
  full_name: string;
  platform_role: string;
  is_active: boolean;
}

type FormState = {
  email: string;
  full_name: string;
  password: string;
  platform_role: "platform_admin" | "sales";
};

const INITIAL_FORM: FormState = {
  email: "",
  full_name: "",
  password: "",
  platform_role: "sales",
};

export default function TeamPage() {
  const [users, setUsers] = useState<PlatformUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<FormState>(INITIAL_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [formLoading, setFormLoading] = useState(false);
  const [forbidden, setForbidden] = useState(false);

  async function loadUsers() {
    setLoading(true);
    const res = await fetch("/api/platform-admin/users");
    if (res.status === 403) { setForbidden(true); return; }
    if (res.ok) setUsers((await res.json()) as PlatformUser[]);
    setLoading(false);
  }

  useEffect(() => { void loadUsers(); }, []);

  function setField(field: keyof FormState, value: string) {
    setForm((f) => ({ ...f, [field]: value }));
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    setFormLoading(true);
    try {
      const res = await fetch("/api/platform-admin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(form),
      });
      const data = (await res.json()) as { detail?: string; email?: string };
      if (!res.ok) { setFormError(data.detail ?? "Failed to create user"); return; }
      setShowForm(false);
      setForm(INITIAL_FORM);
      await loadUsers();
    } catch {
      setFormError("Could not reach server");
    } finally {
      setFormLoading(false);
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
          <p className="pa-page-sub">Internal staff who can access this portal.</p>
        </div>
        <button className="pa-btn-primary" onClick={() => setShowForm(!showForm)}>
          {showForm ? "Cancel" : "Add member"}
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleCreate} className="pa-add-form">
          <h3 className="pa-add-title">New team member</h3>
          <div className="pa-fields">
            <div className="pa-field-row">
              <div className="pa-field">
                <label>Full name</label>
                <input value={form.full_name} onChange={(e) => setField("full_name", e.target.value)} required placeholder="Priya Sharma" />
              </div>
              <div className="pa-field">
                <label>Email</label>
                <input type="email" value={form.email} onChange={(e) => setField("email", e.target.value)} required placeholder="priya@konnexa.com" />
              </div>
            </div>
            <div className="pa-field-row">
              <div className="pa-field">
                <label>Password (min 10 chars)</label>
                <input type="password" value={form.password} onChange={(e) => setField("password", e.target.value)} required minLength={10} />
              </div>
              <div className="pa-field">
                <label>Role</label>
                <select value={form.platform_role} onChange={(e) => setField("platform_role", e.target.value as FormState["platform_role"])}>
                  <option value="sales">Sales — can create orgs only</option>
                  <option value="platform_admin">Platform Admin — full access</option>
                </select>
              </div>
            </div>
          </div>
          {formError && <div className="pa-error">{formError}</div>}
          <div className="pa-add-footer">
            <button type="submit" className="pa-btn-primary" disabled={formLoading}>
              {formLoading ? "Adding…" : "Add member"}
            </button>
          </div>
        </form>
      )}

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
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="pa-td-name">{u.full_name}</td>
                  <td className="pa-td-mono">{u.email}</td>
                  <td>
                    <span className={`pa-role-pill ${u.platform_role === "platform_admin" ? "pa-role-admin" : "pa-role-sales"}`}>
                      {u.platform_role === "platform_admin" ? "Admin" : "Sales"}
                    </span>
                  </td>
                  <td>
                    <span className={`pa-pill ${u.is_active ? "pa-pill-active" : "pa-pill-inactive"}`}>
                      {u.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <style>{styles}</style>
    </div>
  );
}

const styles = `
  .pa-page { max-width: 760px; }
  .pa-page-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 24px; gap: 16px; }
  .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
  .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
  .pa-btn-primary { background: #4f72f8; color: #fff; border: none; border-radius: 7px; padding: 9px 16px; font-size: 13px; font-weight: 500; cursor: pointer; white-space: nowrap; transition: background 0.15s, opacity 0.15s; }
  .pa-btn-primary:hover:not(:disabled) { background: #3d5ee0; }
  .pa-btn-primary:disabled { opacity: 0.55; cursor: not-allowed; }
  .pa-add-form { background: #141720; border: 1px solid #1c2038; border-radius: 10px; padding: 20px 24px; margin-bottom: 24px; }
  .pa-add-title { font-size: 13px; font-weight: 600; color: #9ca3af; letter-spacing: 0.04em; text-transform: uppercase; margin: 0 0 16px; }
  .pa-fields { display: flex; flex-direction: column; gap: 14px; }
  .pa-field-row { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .pa-field { display: flex; flex-direction: column; gap: 6px; }
  .pa-field label { font-size: 12px; font-weight: 500; color: #9ca3af; }
  .pa-field input, .pa-field select { background: #0a0c14; border: 1px solid #2d3148; border-radius: 7px; padding: 9px 12px; font-size: 13px; color: #f1f2f6; outline: none; width: 100%; transition: border-color 0.15s; -webkit-appearance: none; }
  .pa-field input:focus, .pa-field select:focus { border-color: #4f72f8; }
  .pa-error { margin-top: 12px; background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.25); border-radius: 6px; padding: 8px 12px; font-size: 13px; color: #f87171; }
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
  .pa-pill { display: inline-block; padding: 2px 8px; border-radius: 20px; font-size: 11px; font-weight: 500; }
  .pa-pill-active { background: rgba(16,185,129,0.12); color: #10b981; }
  .pa-pill-inactive { background: rgba(107,114,128,0.15); color: #6b7280; }
`;
