"use client";

import { useEffect, useState } from "react";
import { Bell, BellOff } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  notificationsEnabled,
  permissionState,
  requestPermission,
  setNotificationsEnabled,
} from "@/lib/notifications";

/**
 * The app-shell bell: toggles browser notifications for ringing calls and new
 * inbound messages. First enable doubles as the permission-request gesture
 * (browsers only allow requesting from a user click).
 */
export function NotificationsToggle() {
  const [enabled, setEnabled] = useState(true);

  useEffect(() => {
    setEnabled(notificationsEnabled() && permissionState() === "granted");
  }, []);

  async function toggle() {
    if (enabled) {
      setNotificationsEnabled(false);
      setEnabled(false);
      toast("Notifications off");
      return;
    }
    setNotificationsEnabled(true);
    const perm = await requestPermission();
    if (perm === "granted") {
      setEnabled(true);
      toast.success("Notifications on — you'll hear about calls and new messages");
    } else if (perm === "denied") {
      toast.error("Notifications are blocked for this site — allow them in your browser settings");
    } else if (perm === "unsupported") {
      toast.error("This browser doesn't support notifications — sound alerts will still play");
      setEnabled(true);
    }
  }

  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={enabled ? "Disable notifications" : "Enable notifications"}
      title={enabled ? "Notifications on" : "Notifications off — click to enable"}
      onClick={() => void toggle()}
    >
      {enabled ? <Bell className="h-4 w-4" /> : <BellOff className="h-4 w-4 text-muted-foreground" />}
    </Button>
  );
}
