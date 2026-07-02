"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart2,
  Bell,
  ClipboardList,
  FileText,
  LayoutDashboard,
  LogOut,
  Megaphone,
  MessageSquareText,
  PhoneCall,
  Phone,
  Search,
  Settings,
  UsersRound,
} from "lucide-react";

import { Softphone } from "@/components/softphone";
import { SoftphoneProvider } from "@/components/softphone-context";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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
  { href: "/settings", label: "Settings", icon: Settings }
] as const;

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  async function handleLogout() {
    await fetch("/api/logout", { method: "POST" });
    router.push("/login");
    router.refresh();
  }

  return (
    <SoftphoneProvider>
      <div className="min-h-screen bg-background">
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r bg-card lg:block">
        <div className="flex h-16 items-center gap-3 border-b px-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground">
            K
          </div>
          <div>
            <p className="text-sm font-semibold">Konnexa</p>
            <p className="text-xs text-muted-foreground">CPaaS — Voice · SMS · WhatsApp</p>
          </div>
        </div>
        <nav className="flex flex-col justify-between h-[calc(100vh-4rem)] p-3">
          <div className="space-y-1">
            {nav.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium transition-colors",
                    active ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground"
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
      </aside>

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex min-h-16 items-center gap-3 border-b bg-card/95 px-4 backdrop-blur lg:px-6">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <Search className="h-4 w-4 text-muted-foreground" />
            <Input className="max-w-xl border-0 bg-muted shadow-none" placeholder="Search contacts, conversations, calls" />
          </div>
          <Button variant="ghost" size="icon" aria-label="Notifications">
            <Bell className="h-4 w-4" />
          </Button>
        </header>

        <main id="main-content" className="px-4 py-5 lg:px-6">{children}</main>
      </div>

      {/* Persistent, docked agent softphone — present on every page */}
      <Softphone />
    </div>
    </SoftphoneProvider>
  );
}
