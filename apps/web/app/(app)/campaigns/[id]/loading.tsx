export default function Loading() {
  return (
    <div className="space-y-5">
      <div>
        <div className="mb-2 h-4 w-28 animate-pulse rounded bg-muted" />
        <div className="flex items-center gap-3">
          <div className="h-8 w-64 animate-pulse rounded-md bg-muted" />
          <div className="h-6 w-16 animate-pulse rounded-md bg-muted" />
        </div>
        <div className="mt-1 h-4 w-48 animate-pulse rounded bg-muted" />
      </div>
      <div className="h-28 animate-pulse rounded-lg border bg-muted/40" />
      <div className="flex gap-4 border-b pb-0">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-8 w-20 animate-pulse rounded-t bg-muted" />
        ))}
      </div>
      <div className="h-64 animate-pulse rounded-lg border bg-muted/40" />
    </div>
  );
}
