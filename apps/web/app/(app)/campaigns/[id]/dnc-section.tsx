import { getDNCList } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { AddDNCForm } from "./add-dnc-form";

export async function DNCSection({ orgId }: { orgId: string }) {
  // 403 (DNC is supervisor+) must NOT read as an empty DNC list — during a
  // compliance check "No entries" and "you can't see this" are opposite
  // answers (RBAC audit 2026-07-16).
  const dnc = await getDNCList(orgId).then(
    (rows) => rows,
    (err: unknown) =>
      err instanceof Error && err.message.includes("403") ? null : [],
  );

  if (dnc === null) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-muted-foreground">
          The DNC list is managed by supervisors and admins. Calls you disposition as
          &ldquo;do not call&rdquo; are added automatically.
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <AddDNCForm orgId={orgId} />

      <Card>
        <CardHeader>
          <CardTitle>DNC entries ({dnc.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {dnc.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              No entries. The DNC list is shared across all campaigns in your organisation.
            </p>
          ) : (
            <div className="space-y-1">
              {dnc.map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-center justify-between rounded-md border px-3 py-2 text-sm"
                >
                  <div>
                    <span className="font-mono font-medium">{entry.phone}</span>
                    {entry.reason && (
                      <span className="ml-2 text-muted-foreground">— {entry.reason}</span>
                    )}
                  </div>
                  <span className="text-xs text-muted-foreground capitalize">{entry.source}</span>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function DNCSkeleton() {
  return (
    <div className="space-y-4">
      <div className="h-20 animate-pulse rounded-lg border bg-muted/40" />
      <div className="rounded-lg border">
        <div className="border-b p-4">
          <div className="h-5 w-32 animate-pulse rounded bg-muted" />
        </div>
        <div className="space-y-2 p-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-10 animate-pulse rounded bg-muted/40" />
          ))}
        </div>
      </div>
    </div>
  );
}
