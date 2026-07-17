"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";

import type { TeamEntry } from "@/lib/api";

/** Team dropdown for org-wide report viewers — sets ?team= in the URL. */
export function TeamFilter({ teams, current }: { teams: TeamEntry[]; current?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  function apply(teamId: string) {
    const params = new URLSearchParams(searchParams.toString());
    if (teamId) params.set("team", teamId);
    else params.delete("team");
    router.push(`${pathname}?${params.toString()}`);
  }

  return (
    <select
      className="rounded-md border border-input bg-background px-2 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
      value={current ?? ""}
      onChange={(e) => apply(e.target.value)}
      aria-label="Filter by team"
    >
      <option value="">All teams</option>
      {teams.map((t) => (
        <option key={t.id} value={t.id}>
          {t.name}
        </option>
      ))}
    </select>
  );
}
