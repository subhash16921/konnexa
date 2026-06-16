"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Ban } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export function AddDNCForm({ orgId }: { orgId: string }) {
  const router = useRouter();
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!orgId || !phone) return;
    setPending(true);
    const res = await fetch(`/api/organizations/${orgId}/dnc`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone, reason: reason || null }),
    });
    if (res.ok) {
      setPhone("");
      setReason("");
      toast.success(`${phone} added to DNC list`);
      router.refresh();
    } else {
      const data = await res.json().catch(() => ({}));
      toast.error(data.detail ?? "Failed to add to DNC list");
    }
    setPending(false);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Add to DNC list</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="flex gap-2">
          <Input
            placeholder="+91 98765 43210"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className="flex-1"
          />
          <Input
            placeholder="Reason (optional)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className="flex-1"
          />
          <Button type="submit" disabled={!phone || pending}>
            <Ban className="h-4 w-4" />
            Add
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
