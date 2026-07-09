"use client";

import { useEffect } from "react";
import { RotateCcw } from "lucide-react";

import { Button } from "@/components/ui/button";

/** Route-level error boundary for the authenticated app. Catches a render/data
 * error in a single page so a failed panel doesn't blank the whole shell (nav
 * and softphone stay usable), and gives the user a scoped retry. The full-page
 * global-error.tsx remains the last-resort fallback. */
export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Surfaced to App Insights via the global unhandled handler; log for local dev.
    console.error(error);
  }, [error]);

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 p-8 text-center">
      <h2 className="text-lg font-semibold">This section couldn’t load</h2>
      <p className="max-w-md text-sm text-muted-foreground">
        Something went wrong while loading this page. You can retry, or use the navigation to
        continue working.
        {error.digest && (
          <span className="mt-1 block font-mono text-xs opacity-60">ref: {error.digest}</span>
        )}
      </p>
      <Button onClick={reset} variant="outline">
        <RotateCcw className="h-4 w-4" />
        Try again
      </Button>
    </div>
  );
}
