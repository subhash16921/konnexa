export default function ContactsLoading() {
  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="h-7 w-24 animate-pulse rounded-md bg-muted" />
        <div className="h-9 w-28 animate-pulse rounded-md bg-muted" />
      </div>

      {/* Two-column layout */}
      <div className="grid gap-5 xl:grid-cols-[340px_1fr]">
        {/* Left: contact list */}
        <div className="space-y-3">
          <div className="h-9 w-full animate-pulse rounded-md bg-muted" />
          <div className="rounded-lg border">
            <div className="divide-y">
              {[1, 2, 3, 4, 5, 6].map((i) => (
                <div key={i} className="flex items-center gap-3 px-4 py-3">
                  <div className="h-8 w-8 animate-pulse rounded-full bg-muted" />
                  <div className="flex-1 space-y-1.5">
                    <div className="h-4 w-32 animate-pulse rounded bg-muted" />
                    <div className="h-3 w-24 animate-pulse rounded bg-muted" />
                  </div>
                  <div className="h-5 w-12 animate-pulse rounded-full bg-muted" />
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: detail panel */}
        <div className="h-96 animate-pulse rounded-lg border bg-muted/40" />
      </div>
    </div>
  );
}
