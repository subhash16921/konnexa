import * as React from "react";

import { cn } from "@/lib/utils";

type BadgeTone = "default" | "cyan" | "orange" | "rose" | "emerald" | "slate";

const tones: Record<BadgeTone, string> = {
  default: "border-border bg-muted text-foreground",
  cyan: "border-cyan-200 bg-cyan-50 text-cyan-800",
  orange: "border-orange-200 bg-orange-50 text-orange-800",
  rose: "border-rose-200 bg-rose-50 text-rose-800",
  emerald: "border-emerald-200 bg-emerald-50 text-emerald-800",
  slate: "border-slate-200 bg-slate-50 text-slate-700"
};

export function Badge({
  className,
  tone = "default",
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & { tone?: BadgeTone }) {
  return (
    <span
      className={cn(
        "inline-flex min-h-6 items-center rounded-md border px-2 py-0.5 text-xs font-medium",
        tones[tone],
        className
      )}
      {...props}
    />
  );
}

