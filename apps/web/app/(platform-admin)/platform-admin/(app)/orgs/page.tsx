"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import OrgApprovalActions from "./OrgApprovalActions";
import ResendInviteAction from "./ResendInviteAction";
import { paFetch } from "../../pa-client";

interface OrgSummary {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  twilio_status: string;
  approval_status: string;
  seat_limit: number;
  member_count: number;
  owner_email: string | null;
  owner_activated: boolean;
}

interface OrgListResponse {
  items: OrgSummary[];
  total: number;
  page: number;
  page_size: number;
}

const PAGE_SIZE = 25;
const APPROVAL_TABS = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
] as const;

function TwilioStatus({ status }: { status: string }) {
  const map: Record<string, { label: string; color: string }> = {
    active: { label: "Active", color: "#10b981" },
    provisioning: { label: "Provisioning", color: "#f59e0b" },
    failed: { label: "Failed", color: "#ef4444" },
    unprovisioned: { label: "Unprovisioned", color: "#6b7280" },
  };
  const { label, color } = map[status] ?? { label: status, color: "#6b7280" };
  return (
    <span style={{ color, fontSize: 12, fontWeight: 500, whiteSpace: "nowrap" }}>
      <span
        style={{
          display: "inline-block",
          width: 6,
          height: 6,
          borderRadius: "50%",
          background: color,
          marginRight: 5,
          verticalAlign: "middle",
        }}
      />
      {label}
    </span>
  );
}

export default function OrgsPage() {
  const [data, setData] = useState<OrgListResponse | null>(null);
  const [role, setRole] = useState<string>("sales");
  const [search, setSearch] = useState("");
  const [approval, setApproval] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (search.trim()) params.set("q", search.trim());
    if (approval) params.set("approval_status", approval);
    const res = await paFetch(`/api/platform-admin/orgs?${params}`);
    if (res.ok) setData((await res.json()) as OrgListResponse);
    setLoading(false);
  }, [page, search, approval]);

  useEffect(() => {
    const t = setTimeout(() => void load(), search ? 250 : 0); // debounce typing
    return () => clearTimeout(t);
  }, [load, search]);

  useEffect(() => {
    void paFetch("/api/platform-admin/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me: { platform_role?: string } | null) => setRole(me?.platform_role ?? "sales"));
  }, []);

  const isAdmin = role === "platform_admin";
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <div className="pa-page">
      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">Organisations</h1>
          <p className="pa-page-sub">{data ? `${data.total} client${data.total !== 1 ? "s" : ""}` : "…"}</p>
        </div>
        <Link href="/platform-admin/orgs/new" className="pa-btn-primary">
          New client
        </Link>
      </div>

      <div className="pa-filter-bar">
        <input
          className="pa-search"
          placeholder="Search name or slug…"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          aria-label="Search organisations"
        />
        <div className="pa-tabs">
          {APPROVAL_TABS.map((t) => (
            <button
              key={t.value}
              className={`pa-tab ${approval === t.value ? "pa-tab-active" : ""}`}
              onClick={() => {
                setApproval(t.value);
                setPage(1);
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {loading && !data ? (
        <div className="pa-loading">Loading…</div>
      ) : !data || data.items.length === 0 ? (
        <div className="pa-empty">
          <p>No organisations match.</p>
        </div>
      ) : (
        <>
          <div className="pa-table-wrap">
            <table className="pa-table">
              <thead>
                <tr>
                  <th>Organisation</th>
                  <th>Slug</th>
                  <th>Seats</th>
                  <th>Twilio</th>
                  <th>Approval</th>
                  <th>Owner</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((org) => (
                  <tr key={org.id}>
                    <td className="pa-td-name">
                      <Link href={`/platform-admin/orgs/${org.id}`} className="pa-org-link">
                        {org.name}
                      </Link>
                      {!org.is_active && <span className="pa-pill pa-pill-inactive" style={{ marginLeft: 8 }}>Inactive</span>}
                    </td>
                    <td className="pa-td-mono">{org.slug}</td>
                    <td className="pa-td-num">
                      {org.member_count} / {org.seat_limit}
                    </td>
                    <td>
                      <TwilioStatus status={org.twilio_status} />
                    </td>
                    <td>
                      {org.approval_status === "pending" && isAdmin ? (
                        <OrgApprovalActions orgId={org.id} orgName={org.name} ownerEmail={org.owner_email} />
                      ) : (
                        <span
                          className={`pa-pill ${
                            org.approval_status === "approved"
                              ? "pa-pill-active"
                              : org.approval_status === "rejected"
                                ? "pa-pill-rejected"
                                : "pa-pill-pending"
                          }`}
                        >
                          {org.approval_status}
                        </span>
                      )}
                    </td>
                    <td>
                      {org.approval_status !== "approved" ? (
                        <span style={{ color: "#4b5563", fontSize: 12 }}>—</span>
                      ) : org.owner_activated ? (
                        <span className="pa-pill pa-pill-active">Activated</span>
                      ) : (
                        <ResendInviteAction orgId={org.id} ownerEmail={org.owner_email} />
                      )}
                    </td>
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
              <span className="pa-page-info">
                Page {page} of {totalPages}
              </span>
              <button
                className="pa-page-btn"
                disabled={page >= totalPages}
                onClick={() => setPage(page + 1)}
              >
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
  .pa-page { max-width: 1020px; }
  .pa-page-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 20px; gap: 16px; }
  .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
  .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
  .pa-btn-primary { display: inline-block; background: #4f72f8; color: #fff; border: none; border-radius: 7px; padding: 9px 16px; font-size: 13px; font-weight: 500; cursor: pointer; text-decoration: none; white-space: nowrap; transition: background 0.15s; }
  .pa-btn-primary:hover { background: #3d5ee0; }
  .pa-filter-bar { display: flex; gap: 12px; align-items: center; margin-bottom: 16px; flex-wrap: wrap; }
  .pa-search { background: #0a0c14; border: 1px solid #2d3148; border-radius: 7px; padding: 8px 12px; font-size: 13px; color: #f1f2f6; outline: none; width: 260px; transition: border-color 0.15s; }
  .pa-search:focus { border-color: #4f72f8; }
  .pa-search::placeholder { color: #4b5563; }
  .pa-tabs { display: flex; gap: 4px; background: #141720; border: 1px solid #1c2038; border-radius: 8px; padding: 3px; }
  .pa-tab { background: transparent; border: none; color: #9ca3af; font-size: 12px; font-weight: 500; padding: 5px 12px; border-radius: 6px; cursor: pointer; transition: background 0.12s, color 0.12s; }
  .pa-tab:hover { color: #d1d5db; }
  .pa-tab-active { background: #4f72f8; color: #fff; }
  .pa-tab-active:hover { color: #fff; }
  .pa-loading { color: #6b7280; font-size: 13px; padding: 24px 0; }
  .pa-empty { display: flex; flex-direction: column; align-items: center; gap: 16px; padding: 48px 0; color: #6b7280; font-size: 14px; }
  .pa-table-wrap { overflow-x: auto; border: 1px solid #1c2038; border-radius: 10px; }
  .pa-table { width: 100%; border-collapse: collapse; font-size: 13px; }
  .pa-table thead tr { border-bottom: 1px solid #1c2038; }
  .pa-table th { text-align: left; padding: 11px 16px; font-size: 11px; font-weight: 500; color: #6b7280; letter-spacing: 0.04em; text-transform: uppercase; white-space: nowrap; background: #0d0f1a; }
  .pa-table td { padding: 13px 16px; color: #d1d5db; border-bottom: 1px solid #141720; vertical-align: middle; }
  .pa-table tbody tr:last-child td { border-bottom: none; }
  .pa-table tbody tr:hover td { background: #141720; }
  .pa-td-name { color: #f1f2f6; font-weight: 450; white-space: nowrap; }
  .pa-org-link { color: #f1f2f6; text-decoration: none; border-bottom: 1px dotted #2d3148; }
  .pa-org-link:hover { color: #4f72f8; border-bottom-color: #4f72f8; }
  .pa-td-mono { font-family: ui-monospace, Menlo, monospace; font-size: 12px; color: #9ca3af; }
  .pa-td-num { font-variant-numeric: tabular-nums; color: #9ca3af; }
  .pa-pill { display: inline-block; padding: 2px 8px; border-radius: 20px; font-size: 11px; font-weight: 500; letter-spacing: 0.02em; }
  .pa-pill-active { background: rgba(16,185,129,0.12); color: #10b981; }
  .pa-pill-inactive { background: rgba(107,114,128,0.15); color: #6b7280; }
  .pa-pill-pending { background: rgba(245,158,11,0.12); color: #f59e0b; }
  .pa-pill-rejected { background: rgba(239,68,68,0.12); color: #ef4444; }
  .pa-pagination { display: flex; align-items: center; justify-content: center; gap: 16px; margin-top: 16px; }
  .pa-page-btn { background: transparent; color: #9ca3af; border: 1px solid #2d3148; border-radius: 6px; padding: 6px 12px; font-size: 12px; cursor: pointer; }
  .pa-page-btn:hover:not(:disabled) { color: #f1f2f6; border-color: #4b5563; }
  .pa-page-btn:disabled { opacity: 0.4; cursor: not-allowed; }
  .pa-page-info { font-size: 12px; color: #6b7280; }
`;
