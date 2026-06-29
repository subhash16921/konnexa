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
        {children}
        <Toaster richColors position="bottom-right" />
        {aiConnectionString && <Analytics connectionString={aiConnectionString} />}
      </body>
    </html>
  );
}
