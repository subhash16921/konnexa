import { getTemplates } from "@/lib/api";

import { TemplatesClient } from "./templates-client";

export default async function TemplatesPage() {
  const initialTemplates = await getTemplates().catch(() => []);
  return <TemplatesClient initialTemplates={initialTemplates} />;
}
