import { cookies } from "next/headers";
import Link from "next/link";
import OrgApprovalActions from "./OrgApprovalActions";
import ResendInviteAction from "./ResendInviteAction";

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

const API_BASE = (process.env.API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function getToken(): Promise<string | null> {
  const cookieStore = await cookies();
  return cookieStore.get("platform_token")?.value ?? null;
}

async function fetchOrgs(token: string): Promise<OrgSummary[]> {
  try {
    const res = await fetch(`${API_BASE}/internal/platform/orgs`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) return [];
    return (await res.json()) as OrgSummary[];
  } catch {
    return [];
  }
}

async function fetchRole(token: string): Promise<string> {
  try {
    const res = await fetch(`${API_BASE}/internal/platform/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) return "sales";
    const data = (await res.json()) as { platform_role?: string };
    return data.platform_role ?? "sales";
  } catch {
    return "sales";
  }
}

function TwilioStatus({ status }: { status: string }) {
  const map: Record<string, { label: string; color: string }> = {
    active:        { label: "Active",        color: "#10b981" },
    provisioning:  { label: "Provisioning",  color: "#f59e0b" },
    failed:        { label: "Failed",        color: "#ef4444" },
    unprovisioned: { label: "Unprovisioned", color: "#6b7280" },
  };
  const { label, color } = map[status] ?? { label: status, color: "#6b7280" };
  return (
    <span style={{ color, fontSize: 12, fontWeight: 500 }}>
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

export default async function OrgsPage() {
  const token = await getToken();
  const [orgs, role] = token
    ? await Promise.all([fetchOrgs(token), fetchRole(token)])
    : [[], "sales"];
  const isAdmin = role === "platform_admin";
  const pending = orgs.filter((o) => o.approval_status === "pending");
  const rest = orgs.filter((o) => o.approval_status !== "pending");

  return (
    <div className="pa-page">
      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">Organisations</h1>
          <p className="pa-page-sub">
            {orgs.length} client{orgs.length !== 1 ? "s" : ""}
            {pending.length > 0 && (
              <span className="pa-pending-badge">{pending.length} pending approval</span>
            )}
          </p>
        </div>
        <Link href="/platform-admin/orgs/new" className="pa-btn-primary">
          New client
        </Link>
      </div>

      {/* Pending approvals queue */}
      {pending.length > 0 && (
        <div className="pa-pending-section">
          <div className="pa-section-label">
            <span className="pa-dot-amber" />
            Pending approval
          </div>
          <div className="pa-table-wrap">
            <table className="pa-table">
              <thead>
                <tr>
                  <th>Organisation</th>
                  <th>Slug</th>
                  <th>Seats</th>
                  <th>{isAdmin ? "Actions" : "Status"}</th>
                </tr>
              </thead>
              <tbody>
                {pending.map((org) => (
                  <tr key={org.id}>
                    <td className="pa-td-name">{org.name}</td>
                    <td className="pa-td-mono">{org.slug}</td>
                    <td className="pa-td-num">{org.member_count} / {org.seat_limit}</td>
                    <td>
                      {isAdmin ? (
                        <OrgApprovalActions
                          orgId={org.id}
                          orgName={org.name}
                          ownerEmail={org.owner_email}
                        />
                      ) : (
                        <span className="pa-pill pa-pill-pending">Pending approval</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* All other orgs */}
      {rest.length === 0 && pending.length === 0 ? (
        <div className="pa-empty">
          <p>No organisations yet.</p>
          <Link href="/platform-admin/orgs/new" className="pa-btn-primary">
            Create the first one
          </Link>
        </div>
      ) : rest.length > 0 ? (
        <div style={{ marginTop: pending.length > 0 ? 32 : 0 }}>
          {pending.length > 0 && (
            <div className="pa-section-label" style={{ marginBottom: 10 }}>
              <span className="pa-dot-green" />
              All organisations
            </div>
          )}
          <div className="pa-table-wrap">
            <table className="pa-table">
              <thead>
                <tr>
                  <th>Organisation</th>
                  <th>Slug</th>
                  <th>Seats</th>
                  <th>Twilio</th>
                  <th>Status</th>
                  <th>Approval</th>
                  <th>Owner</th>
                </tr>
              </thead>
              <tbody>
                {rest.map((org) => (
                  <tr key={org.id}>
                    <td className="pa-td-name">{org.name}</td>
                    <td className="pa-td-mono">{org.slug}</td>
                    <td className="pa-td-num">{org.member_count} / {org.seat_limit}</td>
                    <td>
                      <TwilioStatus status={org.twilio_status} />
                    </td>
                    <td>
                      <span
                        className={`pa-pill ${org.is_active ? "pa-pill-active" : "pa-pill-inactive"}`}
                      >
                        {org.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                    <td>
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
        </div>
      ) : null}

      <style>{`
        .pa-page { max-width: 960px; }
        .pa-page-header {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          margin-bottom: 28px;
          gap: 16px;
        }
        .pa-page-title {
          font-size: 22px;
          font-weight: 600;
          color: #f1f2f6;
          margin: 0 0 4px;
        }
        .pa-page-sub {
          font-size: 13px;
          color: #6b7280;
          margin: 0;
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .pa-pending-badge {
          display: inline-block;
          background: rgba(245,158,11,0.15);
          color: #f59e0b;
          padding: 2px 8px;
          border-radius: 20px;
          font-size: 11px;
          font-weight: 500;
        }
        .pa-pending-section {
          margin-bottom: 8px;
        }
        .pa-section-label {
          display: flex;
          align-items: center;
          gap: 7px;
          font-size: 11px;
          font-weight: 500;
          text-transform: uppercase;
          letter-spacing: 0.06em;
          color: #6b7280;
          margin-bottom: 10px;
        }
        .pa-dot-amber {
          width: 7px; height: 7px; border-radius: 50%;
          background: #f59e0b; flex-shrink: 0;
        }
        .pa-dot-green {
          width: 7px; height: 7px; border-radius: 50%;
          background: #10b981; flex-shrink: 0;
        }
        .pa-btn-primary {
          display: inline-block;
          background: #4f72f8;
          color: #fff;
          border: none;
          border-radius: 7px;
          padding: 9px 16px;
          font-size: 13px;
          font-weight: 500;
          cursor: pointer;
          text-decoration: none;
          white-space: nowrap;
          transition: background 0.15s;
        }
        .pa-btn-primary:hover { background: #3d5ee0; }
        .pa-empty {
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 16px;
          padding: 60px 0;
          color: #6b7280;
          font-size: 14px;
        }
        .pa-table-wrap {
          overflow-x: auto;
          border: 1px solid #1c2038;
          border-radius: 10px;
        }
        .pa-table {
          width: 100%;
          border-collapse: collapse;
          font-size: 13px;
        }
        .pa-table thead tr { border-bottom: 1px solid #1c2038; }
        .pa-table th {
          text-align: left;
          padding: 11px 16px;
          font-size: 11px;
          font-weight: 500;
          color: #6b7280;
          letter-spacing: 0.04em;
          text-transform: uppercase;
          white-space: nowrap;
          background: #0d0f1a;
        }
        .pa-table td {
          padding: 13px 16px;
          color: #d1d5db;
          border-bottom: 1px solid #141720;
          vertical-align: middle;
        }
        .pa-table tbody tr:last-child td { border-bottom: none; }
        .pa-table tbody tr:hover td { background: #141720; }
        .pa-td-name { color: #f1f2f6; font-weight: 450; }
        .pa-td-mono { font-family: ui-monospace, Menlo, monospace; font-size: 12px; color: #9ca3af; }
        .pa-td-num { font-variant-numeric: tabular-nums; color: #9ca3af; }
        .pa-pill {
          display: inline-block;
          padding: 2px 8px;
          border-radius: 20px;
          font-size: 11px;
          font-weight: 500;
          letter-spacing: 0.02em;
        }
        .pa-pill-active   { background: rgba(16,185,129,0.12); color: #10b981; }
        .pa-pill-inactive { background: rgba(107,114,128,0.15); color: #6b7280; }
        .pa-pill-pending  { background: rgba(245,158,11,0.12); color: #f59e0b; }
        .pa-pill-rejected { background: rgba(239,68,68,0.12); color: #ef4444; }
      `}</style>
    </div>
  );
}
