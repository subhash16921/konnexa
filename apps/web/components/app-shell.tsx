"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart2,
  ClipboardList,
  FileText,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  MessageSquareText,
  PhoneCall,
  Phone,
  Search,
  Settings,
  UsersRound,
  X,
} from "lucide-react";

import { GlobalSearch } from "@/components/global-search";
import { Softphone } from "@/components/softphone";
import { NotificationsToggle } from "@/components/notifications-toggle";
import { hasNoMessaging, isServiceMissing, roleBelow, useOrg } from "@/components/org-context";
import { SoftphoneProvider } from "@/components/softphone-context";
import { Button } from "@/components/ui/button";
import { UserMenu } from "@/components/user-menu";
import { cn } from "@/lib/utils";

const nav = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/inbox", label: "Inbox", icon: MessageSquareText },
  { href: "/contacts", label: "Contacts", icon: UsersRound },
  { href: "/calls", label: "Calls", icon: Phone },
  { href: "/tasks", label: "Tasks", icon: ClipboardList },
  { href: "/templates", label: "Templates", icon: FileText },
  { href: "/campaigns", label: "Campaigns", icon: Megaphone },
  { href: "/dialler/dashboard", label: "Dialler", icon: PhoneCall },
  { href: "/reports", label: "Reports", icon: BarChart2 },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { entitlements, role } = useOrg();

  // Display state only (AD-3): hide nav for whole absent channels once
  // entitlements are loaded; while loading (null) everything stays visible.
  // The active route's item never vanishes under the user's feet.
  // Role gating (audit 2026-07-16, Aircall/NeoDove norms): Templates and
  // Campaigns are management surfaces (agents use templates via the inbox
  // picker and work campaigns through the dialler queue); the Dialler item
  // is the supervisor wallboard. Server guards enforce — this is UX honesty.
  const managementNav = new Set(["/templates", "/campaigns", "/dialler/dashboard"]);
  const visibleNav = nav.filter((item) => {
    if (pathname === item.href || pathname.startsWith(`${item.href}/`)) return true;
    if (managementNav.has(item.href) && roleBelow(role, "supervisor")) return false;
    if (item.href === "/inbox") return !hasNoMessaging(entitlements);
    if (item.href === "/dialler/dashboard") return !isServiceMissing(entitlements, "voice:outbound");
    return true;
  });

  async function handleLogout() {
    await fetch("/api/logout", { method: "POST" });
    router.push("/login");
    router.refresh();
  }

  const sidebarContent = (
    <>
      <div className="flex h-16 items-center gap-3 border-b px-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground">
          K
        </div>
        <div>
          <p className="text-sm font-semibold">Konnexa</p>
          <p className="text-xs text-muted-foreground">CPaaS — Voice · SMS · WhatsApp</p>
        </div>
      </div>
      <nav className="flex h-[calc(100vh-4rem)] flex-col justify-between p-3">
        <div className="space-y-1">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setSidebarOpen(false)}
                className={cn(
                  "flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium transition-colors",
                  active
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </div>
        <div className="pb-10">
          <button
            onClick={handleLogout}
            className="flex h-10 w-full items-center gap-3 rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            <span>Sign out</span>
          </button>
        </div>
      </nav>
    </>
  );

  return (
    <SoftphoneProvider>
      {/* Skip navigation link — visible only on focus (a11y) */}
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:text-primary-foreground"
      >
        Skip to content
      </a>

      <div className="min-h-screen bg-background">
        {/* Desktop sidebar */}
        <aside className="fixed inset-y-0 left-0 hidden w-64 border-r bg-card lg:block">
          {sidebarContent}
        </aside>

        {/* Mobile sidebar overlay */}
        {sidebarOpen && (
          <div
            className="fixed inset-0 z-30 bg-black/40 lg:hidden"
            aria-hidden="true"
            onClick={() => setSidebarOpen(false)}
          />
        )}

        {/* Mobile sidebar drawer */}
        <aside
          className={cn(
            "fixed inset-y-0 left-0 z-40 w-64 border-r bg-card transition-transform lg:hidden",
            sidebarOpen ? "translate-x-0" : "-translate-x-full",
          )}
          aria-label="Navigation"
        >
          <button
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
            className="absolute right-3 top-3 rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
          {sidebarContent}
        </aside>

        <div className="lg:pl-64">
          <header className="sticky top-0 z-20 flex min-h-16 items-center gap-3 border-b bg-card/95 px-4 backdrop-blur lg:px-6">
            <button
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation"
              className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <GlobalSearch />
            <NotificationsToggle />
            <UserMenu />
          </header>

          <main id="main-content" className="px-4 py-5 lg:px-6">
            {children}
          </main>
        </div>

        {/* Persistent, docked agent softphone — present on every page.
            Viewers are read-only (token/availability 403 server-side anyway);
            don't render them a dialer that can only error. */}
        {!roleBelow(role, "agent") && <Softphone />}
      </div>
    </SoftphoneProvider>
  );
}
