import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Konnexa Platform",
  robots: "noindex, nofollow",
};

export default function PlatformAdminRootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return children;
}
