export default function Loading() {
  return (
    <div className="space-y-4">
      <div className="mb-5 flex items-center justify-between">
        <div className="space-y-2">
          <div className="h-7 w-36 animate-pulse rounded-md bg-muted" />
          <div className="h-4 w-96 animate-pulse rounded-md bg-muted" />
        </div>
        <div className="h-9 w-36 animate-pulse rounded-md bg-muted" />
      </div>
      {[1, 2, 3, 4].map((i) => (
        <div key={i} className="rounded-lg border p-4 space-y-3">
          <div className="flex justify-between">
            <div className="h-4 w-48 animate-pulse rounded bg-muted" />
            <div className="h-6 w-16 animate-pulse rounded-md bg-muted" />
          </div>
          <div className="grid grid-cols-3 gap-3">
            {[1, 2, 3].map((j) => (
              <div key={j} className="h-8 animate-pulse rounded bg-muted/60" />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
