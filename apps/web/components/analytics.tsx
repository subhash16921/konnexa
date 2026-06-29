"use client";

import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";

type AI = import("@microsoft/applicationinsights-web").ApplicationInsights;

let aiInstance: AI | null = null;

export function Analytics({ connectionString }: { connectionString: string }) {
  const pathname = usePathname();
  const initialized = useRef(false);

  useEffect(() => {
    if (initialized.current || !connectionString) return;
    initialized.current = true;
    import("@microsoft/applicationinsights-web").then(({ ApplicationInsights }) => {
      aiInstance = new ApplicationInsights({
        config: {
          connectionString,
          enableAutoRouteTracking: false,
          enableCorsCorrelation: true,
          disableFetchTracking: false,
          enableUnhandledPromiseRejectionTracking: true,
        },
      });
      aiInstance.loadAppInsights();
    });
  }, [connectionString]);

  useEffect(() => {
    aiInstance?.trackPageView({ uri: pathname });
  }, [pathname]);

  return null;
}
