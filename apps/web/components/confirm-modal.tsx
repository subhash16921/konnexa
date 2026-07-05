"use client";

import { useEffect } from "react";
import { Trash2, UserMinus } from "lucide-react";

import { Button } from "@/components/ui/button";

type ConfirmModalProps = {
  open: boolean;
  heading: string;
  body: React.ReactNode;
  confirmLabel?: string;
  busyLabel?: string;
  variant?: "danger" | "warning";
  onCancel: () => void;
  onConfirm: () => void;
  busy?: boolean;
};

export function ConfirmModal({
  open,
  heading,
  body,
  confirmLabel = "Delete",
  busyLabel,
  variant = "danger",
  onCancel,
  onConfirm,
  busy = false,
}: ConfirmModalProps) {
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onCancel();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-heading"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4"
      onClick={(e) => { if (e.target === e.currentTarget) onCancel(); }}
    >
      <div className="w-full max-w-sm rounded-xl border bg-background shadow-xl">
        <div className="px-5 py-5 text-center">
          <div
            className={`mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-full ${
              variant === "warning" ? "bg-amber-100" : "bg-rose-100"
            }`}
          >
            {variant === "warning" ? (
              <UserMinus className="h-5 w-5 text-amber-600" aria-hidden="true" />
            ) : (
              <Trash2 className="h-5 w-5 text-rose-600" aria-hidden="true" />
            )}
          </div>
          <h2 id="confirm-modal-heading" className="text-base font-semibold">
            {heading}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{body}</p>
        </div>
        <div className="flex gap-3 border-t px-5 py-4">
          <Button variant="outline" className="flex-1" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button
            className={`flex-1 ${variant === "warning" ? "bg-amber-600 hover:bg-amber-700" : "bg-rose-600 hover:bg-rose-700"}`}
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? (busyLabel ?? `${confirmLabel}ing…`) : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
