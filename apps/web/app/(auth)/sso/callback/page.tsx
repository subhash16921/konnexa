"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

export default function SSOCallbackPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const ran = useRef(false);

  useEffect(() => {
    if (ran.current) return; // OIDC code is single-use — never exchange twice
    ran.current = true;
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");
    const state = params.get("state");
    const idpError = params.get("error_description") || params.get("error");
    if (idpError) {
      setError(idpError);
      return;
    }
    if (!code || !state) {
      setError("Missing sign-in details from the identity provider.");
      return;
    }
    fetch("/api/sso/exchange", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, state }),
    })
      .then(async (res) => {
        if (res.ok) {
          router.push("/dashboard");
          router.refresh();
        } else {
          const d = await res.json().catch(() => ({}));
          setError(d.error ?? "Sign-in failed");
        }
      })
      .catch(() => setError("Could not reach the server."));
  }, [router]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 px-4">
      <div className="text-center">
        {error ? (
          <>
            <p className="mb-3 text-sm text-rose-600">{error}</p>
            <a href="/login" className="text-sm text-primary underline underline-offset-4">
              Back to sign in
            </a>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Completing sign-in…</p>
        )}
      </div>
    </div>
  );
}
