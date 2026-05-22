import { CopyPlus, FileText } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getTemplates } from "@/lib/api";

export default async function TemplatesPage() {
  const templates = await getTemplates().catch(() => []);

  return (
    <>
      <PageHeader
        title="Templates"
        description="Reusable WhatsApp content for reminders, no-show recovery, treatment follow-up, recalls, and campaigns."
        action={{ label: "New template", icon: CopyPlus }}
      />

      {templates.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            No templates yet. Create one to get started.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          {templates.map((template) => (
            <Card key={template.id}>
              <CardHeader>
                <div className="flex min-w-0 items-center gap-2">
                  <FileText className="h-4 w-4 shrink-0 text-primary" />
                  <CardTitle className="truncate">{template.name}</CardTitle>
                </div>
                <Badge tone={template.status === "approved" ? "emerald" : "orange"}>
                  {template.status}
                </Badge>
              </CardHeader>
              <CardContent>
                <Badge tone="slate">{template.kind}</Badge>
                <p className="mt-4 text-sm leading-6 text-muted-foreground">{template.body}</p>
                <Button variant="outline" className="mt-4 w-full">
                  Edit
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
