export default function InboxLoading() {
  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="h-7 w-16 animate-pulse rounded-md bg-muted" />
        <div className="h-9 w-36 animate-pulse rounded-md bg-muted" />
      </div>

      {/* Three-column layout */}
      <div className="grid min-h-[calc(100vh-9rem)] gap-4 xl:grid-cols-[300px_1fr_280px]">
        {/* Left: conversation list */}
        <div className="rounded-lg border">
          <div className="border-b px-4 py-3">
            <div className="h-4 w-16 animate-pulse rounded bg-muted" />
          </div>
          <div className="divide-y">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="flex items-start gap-3 px-4 py-3">
                <div className="h-9 w-9 animate-pulse rounded-full bg-muted" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-4 w-24 animate-pulse rounded bg-muted" />
                  <div className="h-3 w-32 animate-pulse rounded bg-muted" />
                  <div className="h-5 w-12 animate-pulse rounded-full bg-muted" />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Middle: message thread */}
        <div className="flex flex-col rounded-lg border">
          <div className="border-b px-4 py-3">
            <div className="h-4 w-32 animate-pulse rounded bg-muted" />
          </div>
          <div className="flex-1 space-y-3 bg-muted/10 p-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className={`flex ${i % 2 === 0 ? "justify-end" : ""}`}>
                <div className="h-16 w-48 animate-pulse rounded-2xl bg-muted" />
              </div>
            ))}
          </div>
          <div className="border-t p-3">
            <div className="h-14 w-full animate-pulse rounded-md bg-muted" />
          </div>
        </div>

        {/* Right: contact context */}
        <div className="h-full animate-pulse rounded-lg border bg-muted/40" />
      </div>
    </div>
  );
}
