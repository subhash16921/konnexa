"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface InviteDetails {
  invite_id: string;
  org_name: string;
  email: string;
  role: string;
}

function InviteForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token");

  const [details, setDetails] = useState<InviteDetails | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setLoadError("Invalid invite link — no token found.");
      return;
    }
    fetch(`/api/invite-details?token=${token}`)
      .then((r) => {
        if (r.status === 410) throw new Error("This invite has already been used or has expired.");
        if (!r.ok) throw new Error("Invite not found.");
        return r.json();
      })
      .then(setDetails)
      .catch((e) => setLoadError(e.message));
  }, [token]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/accept-invite", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, full_name: fullName, password }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error ?? "Failed to accept invite");
        return;
      }
      router.push("/dashboard");
      router.refresh();
    } catch {
      setError("Could not connect to server");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 px-4">
      <Card className="w-full max-w-sm">
        <CardHeader className="space-y-1 text-center">
          <div className="mx-auto mb-2 flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-primary-foreground font-bold text-lg">
            K
          </div>
          <CardTitle className="text-2xl">You&apos;re invited</CardTitle>
          {details && (
            <p className="text-sm text-muted-foreground">
              Join <span className="font-semibold text-foreground">{details.org_name}</span> as{" "}
              <span className="font-semibold text-foreground">{details.role}</span>
            </p>
          )}
        </CardHeader>

        <CardContent>
          {loadError ? (
            <p className="rounded-md bg-rose-50 px-3 py-4 text-center text-sm text-rose-700">
              {loadError}
            </p>
          ) : !details ? (
            <p className="py-4 text-center text-sm text-muted-foreground">Loading invite…</p>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <label className="text-sm font-medium">Email</label>
                <Input value={details.email} disabled className="bg-muted" />
              </div>

              <div className="space-y-2">
                <label htmlFor="full-name" className="text-sm font-medium">
                  Your full name
                </label>
                <Input
                  id="full-name"
                  placeholder="Dr. Priya Rao"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  autoFocus
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="password" className="text-sm font-medium">
                  Choose a password
                </label>
                <Input
                  id="password"
                  type="password"
                  placeholder="Min. 8 characters"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={8}
                />
              </div>

              {error && (
                <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
              )}

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? "Joining…" : "Join workspace"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function InvitePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-muted/30 px-4">
          <p className="text-sm text-muted-foreground">Loading invite…</p>
        </div>
      }
    >
      <InviteForm />
    </Suspense>
  );
}
