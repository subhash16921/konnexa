import { NextResponse } from "next/server";

const API_BASE = (process.env.API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

// Twilio webhook URLs for this environment — staff plumbing for manually
// provisioned numbers (moved off tenant Settings; Customer Zero feedback).
// Must mirror apps/api twilio_numbers.webhook_urls().
export async function GET() {
  return NextResponse.json({
    sms: `${API_BASE}/v1/webhooks/twilio`,
    voice: `${API_BASE}/v1/webhooks/twilio/voice`,
  });
}
