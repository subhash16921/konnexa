import { Save } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { settingsGroups } from "@/lib/data";

export default function SettingsPage() {
  return (
    <>
      <PageHeader
        title="Settings"
        description="Tenant, staff, WhatsApp channel, webhook, template sync, and dental workflow configuration."
        action={{ label: "Save", icon: Save }}
      />

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card>
          <CardHeader>
            <CardTitle>Organization</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 md:grid-cols-2">
            <label className="space-y-2 text-sm font-medium">
              Clinic name
              <Input defaultValue="Konnexa Dental Clinic" />
            </label>
            <label className="space-y-2 text-sm font-medium">
              Timezone
              <Input defaultValue="Asia/Kolkata" />
            </label>
            <label className="space-y-2 text-sm font-medium">
              WhatsApp provider
              <Input defaultValue="Meta Cloud API" />
            </label>
            <label className="space-y-2 text-sm font-medium">
              Reminder window
              <Input defaultValue="24 hours before appointment" />
            </label>
          </CardContent>
        </Card>

        <div className="space-y-4">
          {settingsGroups.map((group) => {
            const Icon = group.icon;
            return (
              <Card key={group.title}>
                <CardHeader>
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-primary" />
                    <CardTitle>{group.title}</CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="space-y-2">
                  {group.rows.map((row) => (
                    <Button key={row} variant="outline" className="w-full justify-start">
                      {row}
                    </Button>
                  ))}
                </CardContent>
              </Card>
            );
          })}
        </div>
      </div>
    </>
  );
}

