"use client";

/** fetch wrapper for platform-admin client components: an expired/missing
 * platform session (401) redirects to login instead of leaving the page in a
 * broken half-loaded state. */
export async function paFetch(input: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(input, init);
  if (res.status === 401 && typeof window !== "undefined") {
    window.location.href = "/platform-admin/login";
  }
  return res;
}

export function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}
