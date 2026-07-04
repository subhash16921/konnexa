"use client";

import { useEffect, useRef, useState } from "react";
import { MoreHorizontal } from "lucide-react";

interface ActionMenuItem {
  label: string;
  onClick: () => void;
  variant?: "default" | "destructive" | "warning";
  disabled?: boolean;
}

interface ActionMenuProps {
  items: ActionMenuItem[];
  "aria-label"?: string;
}

export function ActionMenu({ items, "aria-label": ariaLabel }: ActionMenuProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function handle(e: MouseEvent | KeyboardEvent) {
      if (e instanceof KeyboardEvent && e.key !== "Escape") return;
      if (e instanceof MouseEvent && ref.current?.contains(e.target as Node)) return;
      setOpen(false);
    }
    document.addEventListener("mousedown", handle);
    document.addEventListener("keydown", handle);
    return () => {
      document.removeEventListener("mousedown", handle);
      document.removeEventListener("keydown", handle);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label={ariaLabel ?? "Row actions"}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <MoreHorizontal className="h-4 w-4" />
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 top-8 z-50 min-w-[160px] rounded-lg border bg-popover shadow-md"
        >
          {items.map((item) => (
            <button
              key={item.label}
              role="menuitem"
              type="button"
              disabled={item.disabled}
              onClick={() => {
                setOpen(false);
                item.onClick();
              }}
              className={`flex w-full items-center px-3 py-2 text-left text-sm first:rounded-t-lg last:rounded-b-lg focus:outline-none focus-visible:bg-muted disabled:pointer-events-none disabled:opacity-40 ${
                item.variant === "destructive"
                  ? "text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/30"
                  : item.variant === "warning"
                    ? "text-amber-600 hover:bg-amber-50 dark:hover:bg-amber-950/30"
                    : "text-foreground hover:bg-muted"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
