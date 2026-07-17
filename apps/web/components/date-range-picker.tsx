"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

/** Custom date-range for Reports. Navigates to ?from_date&to_date, which the
 * server page reads. "Clear" drops back to the day presets. */
export function DateRangePicker({ from, to }: { from?: string; to?: string }) {
  const router = useRouter();
  const [f, setF] = useState(from ?? "");
  const [t, setT] = useState(to ?? "");

  const inp =
    "rounded-md border border-input bg-background px-2 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <div className="flex items-center gap-1.5">
      <input type="date" className={inp} value={f} onChange={(e) => setF(e.target.value)} />
      <span className="text-xs text-muted-foreground">to</span>
      <input type="date" className={inp} value={t} onChange={(e) => setT(e.target.value)} />
      <button
        onClick={() => {
          if (f || t) router.push(`/reports?from=${f}&to=${t}`);
        }}
        className="rounded-md bg-primary px-2.5 py-1 text-sm font-medium text-primary-foreground disabled:opacity-50"
        disabled={!f && !t}
      >
        Apply
      </button>
      {(from || to) && (
        <button
          onClick={() => router.push("/reports")}
          className="px-2 py-1 text-sm text-muted-foreground hover:text-foreground"
        >
          Clear
        </button>
      )}
    </div>
  );
}
