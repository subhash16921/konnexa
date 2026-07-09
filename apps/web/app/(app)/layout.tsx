import { AppShell } from "@/components/app-shell";
import { OrgProvider } from "@/components/org-context";
import { SessionGuard } from "@/components/session-guard";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <OrgProvider>
      <SessionGuard />
      <AppShell>{children}</AppShell>
    </OrgProvider>
  );
}
