import type { Metadata } from "next";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import PlatformNav from "../platform-nav";

export const metadata: Metadata = {
  title: "Konnexa Platform Admin",
  robots: "noindex, nofollow",
};

export default async function PlatformAdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const cookieStore = await cookies();
  const token = cookieStore.get("platform_token");
  if (!token) redirect("/platform-admin/login");

  const API_BASE = (process.env.API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");
  let platformRole = "sales";
  let userEmail = "";

  try {
    const res = await fetch(`${API_BASE}/internal/platform/me`, {
      headers: { Authorization: `Bearer ${token.value}` },
      cache: "no-store",
    });
    if (res.ok) {
      const data = (await res.json()) as { platform_role?: string; email?: string };
      platformRole = data.platform_role ?? "sales";
      userEmail = data.email ?? "";
    } else {
      redirect("/platform-admin/login");
    }
  } catch {
    redirect("/platform-admin/login");
  }

  return (
    <div className="pa-shell">
      <PlatformNav platformRole={platformRole} userEmail={userEmail} />
      <main className="pa-main">{children}</main>
      <style>{`
        *, *::before, *::after { box-sizing: border-box; }
        body { margin: 0; background: #0a0c14; }
        .pa-shell {
          display: flex;
          min-height: 100vh;
          font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
          background: #0a0c14;
          color: #f1f2f6;
        }
        .pa-main {
          flex: 1;
          min-width: 0;
          padding: 32px 36px;
          overflow-x: auto;
        }
        @media (max-width: 700px) {
          .pa-shell { flex-direction: column; }
          .pa-main { padding: 20px 16px; }
        }
      `}</style>
    </div>
  );
}
