// Generic renderer for contact.metadata — the JSONB bag where imported
// CSV columns (renewal_date, plan, …) and email/timezone land. Platform
// screens render it read-only; vertical fields never get real columns.

const INTERNAL_KEYS = new Set(["ctwa"]);

export function humanizeKey(key: string): string {
  return key.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function extraDetailEntries(
  metadata: Record<string, unknown> | null | undefined,
): [string, string][] {
  if (!metadata) return [];
  return Object.entries(metadata)
    .filter(
      ([key, value]) =>
        key.trim() !== "" &&
        !INTERNAL_KEYS.has(key) &&
        (typeof value === "string" || typeof value === "number" || typeof value === "boolean") &&
        String(value).trim() !== "",
    )
    .map(([key, value]) => [key, String(value)]);
}

export function ContactExtraDetails({
  metadata,
  compact = false,
}: {
  metadata: Record<string, unknown> | null | undefined;
  compact?: boolean;
}) {
  const entries = extraDetailEntries(metadata);
  if (entries.length === 0) return null;

  if (compact) {
    return (
      <div className="rounded-lg border bg-muted/30 p-3">
        <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">
          Additional details
        </p>
        <dl className="space-y-1">
          {entries.map(([key, value]) => (
            <div key={key} className="flex items-baseline justify-between gap-2 text-xs">
              <dt
                className="max-w-[55%] shrink-0 truncate text-muted-foreground"
                title={humanizeKey(key)}
              >
                {humanizeKey(key)}
              </dt>
              <dd className="min-w-0 truncate text-right font-medium" title={value}>
                {value}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    );
  }

  return (
    <div>
      <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">
        Additional details
      </p>
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        {entries.map(([key, value]) => (
          <div key={key} className="min-w-0">
            <dt className="text-xs font-medium text-muted-foreground">{humanizeKey(key)}</dt>
            <dd className="mt-0.5 break-words">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
