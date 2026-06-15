import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Konnexa",
  description: "CPaaS — Voice, SMS, and WhatsApp on one platform",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
