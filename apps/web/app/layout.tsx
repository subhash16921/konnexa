import type { Metadata } from "next";
import { Toaster } from "sonner";

import { Analytics } from "@/components/analytics";
import "./globals.css";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Konnexa",
  description: "CPaaS — Voice, SMS, and WhatsApp on one platform",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const aiConnectionString = process.env.APPINSIGHTS_CONNECTION_STRING ?? "";
  return (
    <html lang="en">
      <body>
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-background focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:shadow-lg focus:outline-none focus:ring-2 focus:ring-primary"
        >
          Skip to main content
        </a>
        {children}
        <Toaster richColors position="bottom-right" />
        {aiConnectionString && <Analytics connectionString={aiConnectionString} />}
      </body>
    </html>
  );
}
