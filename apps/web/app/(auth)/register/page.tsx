"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

function toSlug(name: string): string {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9\s-]/g, "")
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-")
    .slice(0, 100);
}

export default function RegisterPage() {
  const router = useRouter();

  const [clinicName, setClinicName] = useState("");
  const [slug, setSlug] = useState("");
  const [seatLimit, setSeatLimit] = useState(5);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  function handleClinicNameChange(value: string) {
    setClinicName(value);
    setSlug(toSlug(value));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await fetch("/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          org_name: clinicName,
          org_slug: slug,
          seat_limit: seatLimit,
          full_name: fullName,
          email,
          password,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        setError(data.error ?? "Registration failed");
        return;
      }

      router.push("/dashboard");
      router.refresh();
    } catch {
      setError("Could not connect to server");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 px-4 py-10">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-1 text-center">
          <div className="mx-auto mb-2 flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-primary-foreground font-bold text-lg">
            K
          </div>
          <CardTitle className="text-2xl">Set up a new clinic</CardTitle>
          <p className="text-sm text-muted-foreground">
            Creates the clinic workspace and their first admin account.
          </p>
        </CardHeader>

        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-6">

            {/* ── Clinic section ── */}
            <div className="space-y-4">
              <div className="flex items-center gap-2">
                <div className="h-px flex-1 bg-border" />
                <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Clinic
                </span>
                <div className="h-px flex-1 bg-border" />
              </div>

              <div className="space-y-2">
                <label htmlFor="clinic-name" className="text-sm font-medium">
                  Clinic name
                </label>
                <Input
                  id="clinic-name"
                  placeholder="Smile Dental Mumbai"
                  value={clinicName}
                  onChange={(e) => handleClinicNameChange(e.target.value)}
                  required
                  autoFocus
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="slug" className="text-sm font-medium">
                  Clinic ID
                  <span className="ml-1 font-normal text-muted-foreground">
                    — auto-generated, editable
                  </span>
                </label>
                <Input
                  id="slug"
                  placeholder="smile-dental-mumbai"
                  value={slug}
                  onChange={(e) => setSlug(toSlug(e.target.value))}
                  required
                  pattern="^[a-z0-9-]+$"
                  title="Lowercase letters, numbers and hyphens only"
                />
                <p className="text-xs text-muted-foreground">
                  Unique internal ID — cannot be changed later.
                </p>
              </div>

              <div className="space-y-2">
                <label htmlFor="seat-limit" className="text-sm font-medium">
                  Staff seats
                </label>
                <Input
                  id="seat-limit"
                  type="number"
                  min={1}
                  max={100}
                  value={seatLimit}
                  onChange={(e) => setSeatLimit(Number(e.target.value))}
                  required
                />
                <p className="text-xs text-muted-foreground">
                  Max number of staff members (including admin). Default: 5.
                </p>
              </div>
            </div>

            {/* ── First admin section ── */}
            <div className="space-y-4">
              <div className="flex items-center gap-2">
                <div className="h-px flex-1 bg-border" />
                <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  First admin
                </span>
                <div className="h-px flex-1 bg-border" />
              </div>

              <div className="space-y-2">
                <label htmlFor="full-name" className="text-sm font-medium">
                  Full name
                </label>
                <Input
                  id="full-name"
                  placeholder="Dr. Priya Rao"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="email" className="text-sm font-medium">
                  Email
                </label>
                <Input
                  id="email"
                  type="email"
                  placeholder="priya@smiledental.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="password" className="text-sm font-medium">
                  Password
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
                <p className="text-xs text-muted-foreground">
                  Share this securely with the clinic admin after setup.
                </p>
              </div>
            </div>

            {error && (
              <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
            )}

            <Button type="submit" className="w-full" disabled={loading}>
              {loading ? "Creating workspace…" : "Create clinic workspace"}
            </Button>

            <p className="text-center text-xs text-muted-foreground">
              Already set up?{" "}
              <a href="/login" className="text-primary underline underline-offset-4">
                Sign in
              </a>
            </p>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
