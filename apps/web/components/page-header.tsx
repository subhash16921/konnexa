import { Button } from "@/components/ui/button";

type PageHeaderProps = {
  title: string;
  description: string;
  action?: {
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    onClick?: () => void;
  };
};

export function PageHeader({ title, description, action }: PageHeaderProps) {
  const ActionIcon = action?.icon;

  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-normal">{title}</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>
      </div>
      {action && ActionIcon ? (
        <Button className="w-full sm:w-auto" onClick={action.onClick}>
          <ActionIcon className="h-4 w-4" />
          {action.label}
        </Button>
      ) : null}
    </div>
  );
}

