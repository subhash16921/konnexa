"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { paFetch } from "../pa-client";

interface Stats {
  total_orgs: number;
  pending_approvals: number;
  provisioning_failed: number;
  owners_pending_activation: number;
  active_staff: number;
}

export default function PlatformDashboardPage() {
  const [stats, setStats] = useState<Stats | null>(null);

  useEffect(() => {
    void paFetch("/api/platform-admin/stats")
      .then((r) => (r.ok ? r.json() : null))
      .then(setStats);
  }, []);

  const cards = stats
    ? [
        {
          label: "Organisations",
          value: stats.total_orgs,
          href: "/platform-admin/orgs",
          accent: "#4f72f8",
          urgent: false,
        },
        {
          label: "Pending approvals",
          value: stats.pending_approvals,
          href: "/platform-admin/orgs",
          accent: "#f59e0b",
          urgent: stats.pending_approvals > 0,
        },
        {
          label: "Provisioning failures",
          value: stats.provisioning_failed,
          href: "/platform-admin/orgs",
          accent: "#ef4444",
          urgent: stats.provisioning_failed > 0,
        },
        {
          label: "Owners awaiting activation",
          value: stats.owners_pending_activation,
          href: "/platform-admin/orgs",
          accent: "#f59e0b",
          urgent: false,
        },
        {
          label: "Active staff",
          value: stats.active_staff,
          href: "/platform-admin/team",
          accent: "#10b981",
          urgent: false,
        },
      ]
    : null;

  return (
    <div className="pa-page">
      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">Dashboard</h1>
          <p className="pa-page-sub">Platform operations at a glance.</p>
        </div>
        <Link href="/platform-admin/orgs/new" className="pa-btn-primary">
          New client
        </Link>
      </div>

      {!cards ? (
        <div className="pa-loading">Loading…</div>
      ) : (
        <div className="pa-kpi-grid">
          {cards.map((c) => (
            <Link key={c.label} href={c.href} className={`pa-kpi ${c.urgent ? "pa-kpi-urgent" : ""}`}>
              <span className="pa-kpi-value" style={{ color: c.accent }}>
                {c.value}
              </span>
              <span className="pa-kpi-label">{c.label}</span>
            </Link>
          ))}
        </div>
      )}

      <div className="pa-quick">
        <h3 className="pa-quick-title">Quick links</h3>
        <div className="pa-quick-links">
          <Link href="/platform-admin/orgs">Organisations</Link>
          <Link href="/platform-admin/orgs/new">Create client org</Link>
          <Link href="/platform-admin/team">Platform team</Link>
          <Link href="/platform-admin/audit">Audit log</Link>
        </div>
      </div>

      <style>{`
        .pa-page { max-width: 920px; }
        .pa-page-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 24px; gap: 16px; }
        .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
        .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
        .pa-btn-primary { display: inline-block; background: #4f72f8; color: #fff; border: none; border-radius: 7px; padding: 9px 16px; font-size: 13px; font-weight: 500; cursor: pointer; text-decoration: none; white-space: nowrap; }
        .pa-btn-primary:hover { background: #3d5ee0; }
        .pa-loading { color: #6b7280; font-size: 13px; padding: 24px 0; }
        .pa-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin-bottom: 32px; }
        .pa-kpi { background: #141720; border: 1px solid #1c2038; border-radius: 10px; padding: 18px 20px; display: flex; flex-direction: column; gap: 4px; text-decoration: none; transition: border-color 0.15s, transform 0.1s; }
        .pa-kpi:hover { border-color: #2d3148; transform: translateY(-1px); }
        .pa-kpi-urgent { border-color: rgba(245,158,11,0.4); }
        .pa-kpi-value { font-size: 30px; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.1; }
        .pa-kpi-label { font-size: 12px; color: #9ca3af; }
        .pa-quick-title { font-size: 12px; font-weight: 600; color: #9ca3af; letter-spacing: 0.04em; text-transform: uppercase; margin: 0 0 12px; }
        .pa-quick-links { display: flex; gap: 10px; flex-wrap: wrap; }
        .pa-quick-links a { background: #141720; border: 1px solid #1c2038; border-radius: 8px; padding: 9px 16px; font-size: 13px; color: #d1d5db; text-decoration: none; transition: border-color 0.15s, color 0.15s; }
        .pa-quick-links a:hover { border-color: #4f72f8; color: #f1f2f6; }
      `}</style>
    </div>
  );
}
