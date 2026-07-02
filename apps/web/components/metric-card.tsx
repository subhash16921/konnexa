import Link from "next/link";

import { Card, CardContent } from "@/components/ui/card";

type MetricCardProps = {
  label: string;
  value: string;
  change: string;
  tone: string;
  icon: React.ComponentType<{ className?: string }>;
  href?: string;
};

export function MetricCard({ label, value, change, tone, icon: Icon, href }: MetricCardProps) {
  const inner = (
    <CardContent className="flex items-center justify-between gap-4">
      <div className="min-w-0">
        <p className="truncate text-sm text-muted-foreground">{label}</p>
        <p className="mt-2 text-3xl font-semibold tracking-normal">{value}</p>
        <p className="mt-1 text-xs text-muted-foreground">{change}</p>
      </div>
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-muted">
        <Icon className={`h-5 w-5 ${tone}`} />
      </div>
    </CardContent>
  );

  if (href) {
    return (
      <Link href={href} className="block transition-opacity hover:opacity-80">
        <Card>{inner}</Card>
      </Link>
    );
  }

  return <Card>{inner}</Card>;
}
