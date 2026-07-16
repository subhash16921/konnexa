"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Circle, X } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export type OnboardingStep = { label: string; done: boolean; href: string };

// First-run guidance: appears until every step is done (or dismissed), then
// never again. Steps are derived server-side from real org data — no state
// to maintain, nothing to get out of sync.
export function OnboardingChecklist({ steps }: { steps: OnboardingStep[] }) {
  const [dismissed, setDismissed] = useState(true);
  useEffect(() => {
    try {
      setDismissed(localStorage.getItem("konnexa-onboarding-dismissed") === "1");
    } catch {
      setDismissed(false);
    }
  }, []);

  const remaining = steps.filter((s) => !s.done).length;
  if (remaining === 0 || dismissed) return null;

  return (
    <Card className="border-primary/30 bg-primary/[0.03]">
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>
          Getting started — {steps.length - remaining}/{steps.length} done
        </CardTitle>
        <button
          aria-label="Dismiss getting-started checklist"
          className="text-muted-foreground hover:text-foreground"
          onClick={() => {
            try {
              localStorage.setItem("konnexa-onboarding-dismissed", "1");
            } catch {
              /* storage blocked — dismiss for this session only */
            }
            setDismissed(true);
          }}
        >
          <X className="h-4 w-4" />
        </button>
      </CardHeader>
      <CardContent className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {steps.map((s) => (
          <Link
            key={s.label}
            href={s.href}
            className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm transition-colors ${
              s.done
                ? "border-emerald-200 bg-emerald-50/50 text-muted-foreground line-through dark:border-emerald-900 dark:bg-emerald-950/20"
                : "hover:bg-muted/60"
            }`}
          >
            {s.done ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            ) : (
              <Circle className="h-4 w-4 shrink-0 text-muted-foreground" />
            )}
            {s.label}
          </Link>
        ))}
      </CardContent>
    </Card>
  );
}
