"use client";

import { useCallback, useEffect, useState } from "react";

import { formatDateTime, paFetch } from "../../pa-client";

interface AuditEntry {
  id: string;
  actor_email: string;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  meta: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

interface AuditList {
  items: AuditEntry[];
  total: number;
  page: number;
  page_size: number;
}

const PAGE_SIZE = 50;
const KNOWN_ACTIONS = [
  "",
  "login",
  "create_org",
  "approve_org",
  "reject_org",
  "update_org",
  "resend_owner_invite",
  "retry_provisioning",
  "create_platform_user",
  "update_platform_user",
  "resend_staff_invite",
];

export default function AuditPage() {
  const [data, setData] = useState<AuditList | null>(null);
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [forbidden, setForbidden] = useState(false);

  const load = useCallback(async () => {
    const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (actor.trim()) params.set("actor", actor.trim());
    if (action) params.set("action", action);
    const res = await paFetch(`/api/platform-admin/audit?${params}`);
    if (res.status === 403) {
      setForbidden(true);
      return;
    }
    if (res.ok) setData((await res.json()) as AuditList);
  }, [page, actor, action]);

  useEffect(() => {
    const t = setTimeout(() => void load(), actor ? 250 : 0);
    return () => clearTimeout(t);
  }, [load, actor]);

  if (forbidden) {
    return (
      <div className="pa-page">
        <div className="pa-forbidden">This section requires platform_admin role.</div>
        <style>{styles}</style>
      </div>
    );
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <div className="pa-page">
      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">Audit log</h1>
          <p className="pa-page-sub">
            Every staff action, immutably recorded.{data ? ` ${data.total} events.` : ""}
          </p>
        </div>
      </div>

      <div className="pa-filter-bar">
        <input
          className="pa-search"
          placeholder="Filter by actor email…"
          value={actor}
          onChange={(e) => {
            setActor(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by actor"
        />
        <select
          className="pa-select"
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by action"
        >
          {KNOWN_ACTIONS.map((a) => (
            <option key={a} value={a}>
              {a === "" ? "All actions" : a}
            </option>
          ))}
        </select>
      </div>

      {!data ? (
        <div className="pa-loading">Loading…</div>
      ) : data.items.length === 0 ? (
        <div className="pa-loading">No events match.</div>
      ) : (
        <>
          <div className="pa-table-wrap">
            <table className="pa-table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Resource</th>
                  <th>Details</th>
                  <th>IP</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((a) => (
                  <tr key={a.id}>
                    <td className="pa-td-dim">{formatDateTime(a.created_at)}</td>
                    <td className="pa-mono">{a.actor_email}</td>
                    <td>
                      <span className="pa-action">{a.action}</span>
                    </td>
                    <td className="pa-td-dim">
                      {a.resource_type ? `${a.resource_type}` : "—"}
                    </td>
                    <td className="pa-mono pa-meta">
                      {a.meta && Object.keys(a.meta).length > 0 ? JSON.stringify(a.meta) : "—"}
                    </td>
                    <td className="pa-td-dim pa-mono">{a.ip_address ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {totalPages > 1 && (
            <div className="pa-pagination">
              <button className="pa-page-btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                ← Prev
              </button>
              <span className="pa-page-info">Page {page} of {totalPages}</span>
              <button className="pa-page-btn" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
                Next →
              </button>
            </div>
          )}
        </>
      )}

      <style>{styles}</style>
    </div>
  );
}

const styles = `
  .pa-page { max-width: 1080px; }
  .pa-page-header { margin-bottom: 20px; }
  .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
  .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
  .pa-filter-bar { display: flex; gap: 12px; align-items: center; margin-bottom: 16px; flex-wrap: wrap; }
  .pa-search, .pa-select { background: #0a0c14; border: 1px solid #2d3148; border-radius: 7px; padding: 8px 12px; font-size: 13px; color: #f1f2f6; outline: none; transition: border-color 0.15s; }
  .pa-search { width: 240px; }
  .pa-search:focus, .pa-select:focus { border-color: #4f72f8; }
  .pa-search::placeholder { color: #4b5563; }
  .pa-loading { color: #6b7280; font-size: 13px; padding: 24px 0; }
  .pa-forbidden { color: #f87171; font-size: 13px; padding: 24px 0; }
  .pa-table-wrap { overflow-x: auto; border: 1px solid #1c2038; border-radius: 10px; }
  .pa-table { width: 100%; border-collapse: collapse; font-size: 12px; }
  .pa-table thead tr { border-bottom: 1px solid #1c2038; }
  .pa-table th { text-align: left; padding: 10px 14px; font-size: 11px; font-weight: 500; color: #6b7280; letter-spacing: 0.04em; text-transform: uppercase; background: #0d0f1a; white-space: nowrap; }
  .pa-table td { padding: 10px 14px; color: #d1d5db; border-bottom: 1px solid #141720; vertical-align: top; }
  .pa-table tbody tr:last-child td { border-bottom: none; }
  .pa-td-dim { color: #6b7280; white-space: nowrap; }
  .pa-mono { font-family: ui-monospace, Menlo, monospace; font-size: 11px; }
  .pa-meta { color: #4b5563; max-width: 340px; word-break: break-all; }
  .pa-action { color: #4f72f8; font-weight: 600; }
  .pa-pagination { display: flex; align-items: center; justify-content: center; gap: 16px; margin-top: 16px; }
  .pa-page-btn { background: transparent; color: #9ca3af; border: 1px solid #2d3148; border-radius: 6px; padding: 6px 12px; font-size: 12px; cursor: pointer; }
  .pa-page-btn:hover:not(:disabled) { color: #f1f2f6; border-color: #4b5563; }
  .pa-page-btn:disabled { opacity: 0.4; cursor: not-allowed; }
  .pa-page-info { font-size: 12px; color: #6b7280; }
`;
