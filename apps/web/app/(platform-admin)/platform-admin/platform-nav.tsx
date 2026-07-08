"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

interface Props {
  platformRole: string;
  userEmail: string;
}

const NAV_ITEMS = [
  { href: "/platform-admin", label: "Dashboard", roles: ["platform_admin", "sales"] },
  { href: "/platform-admin/orgs", label: "Organisations", roles: ["platform_admin", "sales"] },
  { href: "/platform-admin/orgs/new", label: "New client", roles: ["platform_admin", "sales"] },
  { href: "/platform-admin/team", label: "Team", roles: ["platform_admin"] },
  // Client-agnostic onboarding reference (Story 4.2) — lands on the first
  // runbook; the page's own pills switch between the three docs.
  {
    href: "/platform-admin/runbooks/dlt-runbook",
    label: "Runbooks",
    roles: ["platform_admin", "sales"],
  },
  { href: "/platform-admin/audit", label: "Audit log", roles: ["platform_admin"] },
];

export default function PlatformNav({ platformRole, userEmail }: Props) {
  const pathname = usePathname();
  const router = useRouter();

  async function handleLogout() {
    await fetch("/api/platform-admin/logout", { method: "POST" });
    router.push("/platform-admin/login");
  }

  const items = NAV_ITEMS.filter((item) => item.roles.includes(platformRole));

  function isActive(href: string): boolean {
    if (pathname === href) return true;
    // The Runbooks item deep-links to one runbook but owns the whole subtree.
    if (href.startsWith("/platform-admin/runbooks")) {
      return pathname.startsWith("/platform-admin/runbooks");
    }
    // Dashboard and "New client" are exact-match only; Organisations owns its
    // subtree (e.g. the org detail page) except the /new form.
    if (href === "/platform-admin" || href === "/platform-admin/orgs/new") return false;
    return pathname.startsWith(`${href}/`) && pathname !== "/platform-admin/orgs/new";
  }

  return (
    <nav className="pa-nav">
      <div className="pa-nav-top">
        <div className="pa-nav-brand">
          <span className="pa-nav-logo">K</span>
          <div>
            <div className="pa-nav-name">Konnexa</div>
            <div className="pa-nav-env">Platform Admin</div>
          </div>
        </div>

        <ul className="pa-nav-links">
          {items.map((item) => (
            <li key={item.href}>
              <Link href={item.href} className={`pa-nav-link${isActive(item.href) ? " active" : ""}`}>
                {item.label}
              </Link>
            </li>
          ))}
        </ul>
      </div>

      <div className="pa-nav-footer">
        <div className="pa-nav-user">
          <div className="pa-nav-avatar">{userEmail[0]?.toUpperCase() ?? "?"}</div>
          <div className="pa-nav-user-info">
            <div className="pa-nav-user-email">{userEmail}</div>
            <div className="pa-nav-user-role">
              {platformRole === "platform_admin" ? "Admin" : "Sales"}
            </div>
          </div>
        </div>
        <button className="pa-nav-logout" onClick={handleLogout}>
          Sign out
        </button>
      </div>

      <style>{`
        .pa-nav {
          width: 216px;
          flex-shrink: 0;
          background: #0d0f1a;
          border-right: 1px solid #1c2038;
          display: flex;
          flex-direction: column;
          justify-content: space-between;
          padding: 24px 0 0;
        }
        .pa-nav-top { padding: 0 16px; }
        .pa-nav-brand {
          display: flex;
          align-items: center;
          gap: 10px;
          padding: 0 4px 24px;
          border-bottom: 1px solid #1c2038;
          margin-bottom: 20px;
        }
        .pa-nav-logo {
          width: 30px;
          height: 30px;
          background: #4f72f8;
          border-radius: 7px;
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 14px;
          font-weight: 700;
          color: #fff;
          flex-shrink: 0;
        }
        .pa-nav-name {
          font-size: 13px;
          font-weight: 600;
          color: #f1f2f6;
          line-height: 1.2;
        }
        .pa-nav-env {
          font-size: 10px;
          color: #4b5563;
          letter-spacing: 0.05em;
          text-transform: uppercase;
          line-height: 1.2;
        }
        .pa-nav-links {
          list-style: none;
          margin: 0;
          padding: 0;
          display: flex;
          flex-direction: column;
          gap: 2px;
        }
        .pa-nav-link {
          display: block;
          padding: 8px 12px;
          border-radius: 7px;
          font-size: 13px;
          font-weight: 450;
          color: #6b7280;
          text-decoration: none;
          transition: color 0.12s, background 0.12s;
        }
        .pa-nav-link:hover { color: #d1d5db; background: #141720; }
        .pa-nav-link.active { color: #c7d2fe; background: rgba(79,114,248,0.12); }
        .pa-nav-footer {
          border-top: 1px solid #1c2038;
          padding: 16px;
        }
        .pa-nav-user {
          display: flex;
          align-items: center;
          gap: 10px;
          margin-bottom: 12px;
        }
        .pa-nav-avatar {
          width: 28px;
          height: 28px;
          border-radius: 50%;
          background: #222640;
          color: #9ca3af;
          font-size: 12px;
          font-weight: 600;
          display: flex;
          align-items: center;
          justify-content: center;
          flex-shrink: 0;
        }
        .pa-nav-user-email {
          font-size: 11px;
          color: #9ca3af;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
          max-width: 130px;
        }
        .pa-nav-user-role {
          font-size: 10px;
          color: #4b5563;
          letter-spacing: 0.04em;
          text-transform: uppercase;
        }
        .pa-nav-logout {
          width: 100%;
          background: transparent;
          border: 1px solid #222640;
          border-radius: 6px;
          padding: 6px 10px;
          font-size: 12px;
          color: #6b7280;
          cursor: pointer;
          transition: color 0.12s, border-color 0.12s;
          text-align: left;
        }
        .pa-nav-logout:hover { color: #d1d5db; border-color: #374151; }
        @media (max-width: 700px) {
          .pa-nav { width: 100%; border-right: none; border-bottom: 1px solid #1c2038; padding: 16px; }
          .pa-nav-links { flex-direction: row; flex-wrap: wrap; }
          .pa-nav-footer { display: none; }
        }
      `}</style>
    </nav>
  );
}
