import Link from "next/link";
import { getCampaigns } from "@/lib/api";
import { CampaignList } from "./campaign-list";

export default async function CampaignsPage() {
  const campaigns = await getCampaigns().catch(() => []);
  return <CampaignList initialCampaigns={campaigns} />;
}
