"use client";

import { useState, useEffect, useCallback } from "react";

interface OrgSummary {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  twilio_status: string;
  seat_limit: number;
  member_count: number;
}

interface CreateOrgResult {
  org: { id: string; name: string; slug: string };
  owner_email: string;
  owner_user_id: string;
}

const STATUS_COLOR: Record<string, string> = {
  active: "text-emerald-400",
  provisioning: "text-amber-400",
  failed: "text-red-400",
  unprovisioned: "text-slate-400",
};

const inp =
  "w-full rounded-md border border-slate-700 bg-slate-800 px-3 py-2 text-sm" +
  " placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500";
const btn =
  "rounded-md px-4 py-2 text-sm font-medium transition-colors disabled:opacity-50";

export default function InternalAdminPage() {
  const [key, setKey] = useState("");
  const [authed, setAuthed] = useState(false);
  const [orgs, setOrgs] = useState<OrgSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Create org form state
  const [form, setForm] = useState({
    org_name: "",
    org_slug: "",
    owner_full_name: "",
    owner_email: "",
    owner_password: "",
    seat_limit: "10",
    timezone: "Asia/Kolkata",
  });
  const [creating, setCreating] = useState(false);
  const [createResult, setCreateResult] = useState<CreateOrgResult | null>(null);
  const [createError, setCreateError] = useState("");

  const loadOrgs = useCallback(async (adminKey: string) => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch("/api/internal/orgs", {
        headers: { "x-internal-key": adminKey },
      });
      if (res.status === 401) {
        setError("Invalid admin key");
        setAuthed(false);
        return;
      }
      if (!res.ok) throw new Error(`Error ${res.status}`);
      setOrgs(await res.json());
      setAuthed(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load orgs");
    } finally {
      setLoading(false);
    }
  }, []);

  function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    if (key.trim()) void loadOrgs(key.trim());
  }

  function fieldSetter(field: string) {
    return (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm((prev) => ({ ...prev, [field]: e.target.value }));
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    setCreateError("");
    setCreateResult(null);
    try {
      const res = await fetch("/api/internal/orgs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-internal-key": key },
        body: JSON.stringify({ ...form, seat_limit: Number(form.seat_limit) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail ?? `Error ${res.status}`);
      setCreateResult(data as CreateOrgResult);
      setForm({
        org_name: "",
        org_slug: "",
        owner_full_name: "",
        owner_email: "",
        owner_password: "",
        seat_limit: "10",
        timezone: "Asia/Kolkata",
      });
      void loadOrgs(key);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Create failed");
    } finally {
      setCreating(false);
    }
  }

  if (!authed) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <div className="w-full max-w-sm rounded-xl border border-slate-800 bg-slate-900 p-8">
          <h1 className="mb-6 text-lg font-semibold text-slate-100">Konnexa Internal Admin</h1>
          {error && <p className="mb-4 rounded-md bg-red-900/40 px-3 py-2 text-sm text-red-400">{error}</p>}
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-400">Admin Key</label>
              <input
                type="password"
                className={inp}
                value={key}
                onChange={(e) => setKey(e.target.value)}
                placeholder="Enter INTERNAL_ADMIN_KEY"
                autoFocus
              />
            </div>
            <button
              type="submit"
              disabled={!key.trim()}
              className={`${btn} w-full bg-indigo-600 text-white hover:bg-indigo-700`}
            >
              Authenticate
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl p-8">
      <div className="mb-8 flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-100">Konnexa Internal Admin</h1>
        <button
          onClick={() => void loadOrgs(key)}
          disabled={loading}
          className={`${btn} border border-slate-700 text-slate-300 hover:bg-slate-800`}
        >
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>

      {/* Create org */}
      <div className="mb-8 rounded-xl border border-slate-800 bg-slate-900 p-6">
        <h2 className="mb-4 text-sm font-semibold uppercase tracking-wider text-slate-400">
          Create New Organisation
        </h2>
        {createResult && (
          <div className="mb-4 rounded-md border border-emerald-800 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-300">
            <p className="font-medium">Organisation created</p>
            <p className="mt-1 font-mono text-xs">Org: {createResult.org.name} ({createResult.org.slug})</p>
            <p className="font-mono text-xs">Owner: {createResult.owner_email}</p>
          </div>
        )}
        {createError && (
          <p className="mb-4 rounded-md bg-red-900/40 px-3 py-2 text-sm text-red-400">{createError}</p>
        )}
        <form onSubmit={handleCreate} className="grid grid-cols-2 gap-4">
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Org Name</label>
            <input className={inp} value={form.org_name} onChange={fieldSetter("org_name")} placeholder="Acme Dental" required />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Org Slug</label>
            <input className={inp} value={form.org_slug} onChange={fieldSetter("org_slug")} placeholder="acme-dental" pattern="[a-z0-9-]+" required />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Owner Full Name</label>
            <input className={inp} value={form.owner_full_name} onChange={fieldSetter("owner_full_name")} placeholder="Jane Smith" required />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Owner Email</label>
            <input className={inp} type="email" value={form.owner_email} onChange={fieldSetter("owner_email")} placeholder="jane@acme.com" required />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Owner Password</label>
            <input className={inp} type="password" value={form.owner_password} onChange={fieldSetter("owner_password")} placeholder="min 8 chars" minLength={8} required />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Seat Limit</label>
            <input className={inp} type="number" value={form.seat_limit} onChange={fieldSetter("seat_limit")} min={1} max={1000} required />
          </div>
          <div>
            <label className="mb-1.5 block text-xs text-slate-400">Timezone</label>
            <select className={inp} value={form.timezone} onChange={fieldSetter("timezone")}>
              <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
              <option value="Asia/Dubai">Asia/Dubai (GST)</option>
              <option value="Asia/Singapore">Asia/Singapore (SGT)</option>
              <option value="Europe/London">Europe/London (GMT)</option>
              <option value="America/New_York">America/New_York (ET)</option>
              <option value="America/Chicago">America/Chicago (CT)</option>
              <option value="America/Los_Angeles">America/Los_Angeles (PT)</option>
              <option value="UTC">UTC</option>
            </select>
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={creating}
              className={`${btn} w-full bg-indigo-600 text-white hover:bg-indigo-700`}
            >
              {creating ? "Creating…" : "Create Organisation"}
            </button>
          </div>
        </form>
      </div>

      {/* Org list */}
      <div className="rounded-xl border border-slate-800 bg-slate-900">
        <div className="border-b border-slate-800 px-6 py-4">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
            All Organisations ({orgs.length})
          </h2>
        </div>
        {orgs.length === 0 ? (
          <p className="px-6 py-8 text-sm text-slate-500">No organisations yet.</p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-left text-xs text-slate-500">
                <th className="px-6 py-3 font-medium">Name / Slug</th>
                <th className="px-4 py-3 font-medium">Twilio</th>
                <th className="px-4 py-3 font-medium">Seats</th>
                <th className="px-4 py-3 font-medium">Members</th>
                <th className="px-4 py-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {orgs.map((org) => (
                <tr key={org.id} className="border-b border-slate-800/50 hover:bg-slate-800/30">
                  <td className="px-6 py-3">
                    <p className="font-medium text-slate-100">{org.name}</p>
                    <p className="font-mono text-xs text-slate-500">{org.slug}</p>
                  </td>
                  <td className="px-4 py-3">
                    <span className={`text-xs font-mono ${STATUS_COLOR[org.twilio_status] ?? "text-slate-400"}`}>
                      {org.twilio_status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-slate-300">{org.seat_limit}</td>
                  <td className="px-4 py-3 text-slate-300">{org.member_count}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                        org.is_active
                          ? "bg-emerald-900/40 text-emerald-400"
                          : "bg-red-900/40 text-red-400"
                      }`}
                    >
                      {org.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
