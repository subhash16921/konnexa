import { cookies } from "next/headers";
import { redirect } from "next/navigation";

const BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// ── Types ─────────────────────────────────────────────────────────────────────

export interface Tag {
  id: string;
  organization_id: string;
  name: string;
  color: string;
  created_at: string;
  updated_at: string;
}

export interface Contact {
  id: string;
  organization_id: string;
  display_name: string;
  given_name: string | null;
  family_name: string | null;
  lifecycle_stage: string;
  source: string | null;
  consent_status: string;
  metadata?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  channels: ContactChannel[];
  tags: Tag[];
}

export interface ContactChannel {
  id: string;
  channel_type: string;
  channel_value: string;
  provider_identity: string | null;
  is_primary: boolean;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  id: string;
  organization_id: string;
  contact_id: string;
  contact_display_name: string | null;
  channel_type: string;
  subject: string | null;
  status: string;
  priority: string;
  last_message_at: string | null;
  assigned_to_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface Call {
  id: string;
  organization_id: string;
  direction: string;
  call_type: string;
  status: string;
  from_number: string | null;
  to_number: string | null;
  duration_seconds: number | null;
  started_at: string | null;
  ended_at: string | null;
  twilio_call_sid: string | null;
  recording_url: string | null;
  disposition: string | null;
  notes: string | null;
  contact_name: string | null;
  ai_summary: string | null;
  agent_user_id: string | null;
}

export interface Message {
  id: string;
  organization_id: string;
  conversation_id: string;
  direction: "inbound" | "outbound";
  channel_type: string;
  message_type: string;
  body: string | null;
  status: string;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Task {
  id: string;
  organization_id: string;
  contact_id: string | null;
  contact_display_name: string | null;
  conversation_id: string | null;
  assigned_to_user_id: string | null;
  title: string;
  status: string;
  priority: string;
  due_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Me {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
}

export interface Member {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  status: string;
}

export interface Template {
  id: string;
  organization_id: string;
  name: string;
  kind: string;
  channel_type: string;
  language: string;
  provider_template_name: string | null;
  body: string;
  variables: Record<string, unknown>;
  status: string;
  dlt_template_id: string | null;
  dlt_header: string | null;
  created_at: string;
  updated_at: string;
}

export interface Campaign {
  id: string;
  organization_id: string;
  template_id: string | null;
  channel_account_id: string | null;
  name: string;
  campaign_type: string;
  audience_filter: Record<string, unknown>;
  status: string;
  scheduled_at: string | null;
  sent_at: string | null;
  calling_hours_start: string | null;
  calling_hours_end: string | null;
  campaign_timezone: string | null;
  max_daily_attempts: number;
  acw_timeout_seconds: number;
  amd_enabled: boolean;
  voicemail_recording_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface CampaignRecipient {
  id: string;
  contact_id: string;
  display_name: string | null;
  phone: string | null;
  status: string;
  attempt_count: number;
  daily_attempt_count: number;
  is_dnc: boolean;
  last_attempt_at: string | null;
  disposition_code: string | null;
}

export interface DispositionCode {
  id: string;
  code: string;
  label: string;
  is_default: boolean;
  triggers_dnc: boolean;
  retry_after_min: number | null;
  max_retries: number;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface DNCEntry {
  id: string;
  phone: string;
  source: string;
  reason: string | null;
  added_by_user_id: string | null;
  created_at: string;
}

export interface DiallerSession {
  id: string;
  campaign_id: string;
  agent_user_id: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  last_active_at: string;
}

export interface AgentState {
  session_id: string | null;
  campaign_id: string | null;
  status: string | null;
  current_campaign_call_id: string | null;
  current_contact_name: string | null;
  current_contact_phone: string | null;
  // Empty string = not yet known (Redis hash merge semantics) — treat falsy as absent.
  current_call_id?: string | null;
  current_contact_id?: string | null;
}

/** AI call notes (Story 2.2/2.3) — GET /api/calls/{id}/ai-notes. */
export interface CallAINotes {
  status: "pending" | "completed" | "failed";
  summary: string | null;
  suggested_disposition: string | null;
  task_draft: { title: string; description: string | null; due_hint: string | null } | null;
  language: string | null;
  latency_ms: number | null;
}

export interface AgentSessionSnapshot {
  session_id: string;
  agent_user_id: string;
  campaign_id: string;
  session_status: string;
  agent_status: string | null;
  current_campaign_call_id: string | null;
  campaign_stats: {
    total: number;
    dialled: number;
    connected: number;
    pending: number;
    dnc_skipped: number;
    exhausted: number;
  };
}

export interface CampaignStats {
  total: number;
  dialled: number;
  connected: number;
  pending: number;
  dnc_skipped: number;
  exhausted: number;
}

export interface DayCount {
  date: string;
  count: number;
}

export interface ReportsSummary {
  period_days: number;
  scope: "personal" | "team" | "org";
  total_conversations: number;
  conversations_open: number;
  conversations_resolved: number;
  conversations_by_day: DayCount[];
  total_calls: number;
  calls_completed: number;
  calls_missed: number;
  calls_inbound: number;
  calls_outbound: number;
  tasks_open: number;
  tasks_completed: number;
  tasks_high_priority: number;
  messages_sent: number;
  messages_received: number;
}

// ── Fetch helper ──────────────────────────────────────────────────────────────

async function apiFetch<T>(path: string, revalidate: number | false = 30): Promise<T> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;

  const headers: Record<string, string> = {};
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE}/v1${path}`, {
    headers,
    next: { revalidate: revalidate === false ? 0 : revalidate },
    cache: revalidate === false ? "no-store" : undefined,
  });
  // Expired/invalid session: send the user back to login instead of surfacing
  // a generic error page. (The cookie's maxAge matches the JWT TTL, so this
  // mainly catches skew and revoked tokens.)
  if (res.status === 401) redirect("/login?expired=1");
  if (!res.ok) throw new Error(`API ${path} returned ${res.status}`);
  return res.json() as Promise<T>;
}

// ── Fetchers ──────────────────────────────────────────────────────────────────

export interface Page<T> {
  items: T[];
  nextCursor: string | null;
}

/** Server-side fetch that also captures the X-Next-Cursor keyset cursor, so the
 * client can offer "Load more" starting from the first page. */
async function apiFetchPage<T>(path: string): Promise<Page<T>> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${BASE}/v1${path}`, { headers, cache: "no-store" });
  if (res.status === 401) redirect("/login?expired=1");
  if (!res.ok) throw new Error(`API ${path} returned ${res.status}`);
  return { items: (await res.json()) as T[], nextCursor: res.headers.get("X-Next-Cursor") };
}

export function getContacts() {
  return apiFetch<Contact[]>("/contacts");
}

export function getContactsPage() {
  return apiFetchPage<Contact>("/contacts");
}

export function getTags() {
  return apiFetch<Tag[]>("/tags");
}

export function getContact(id: string) {
  return apiFetch<Contact>(`/contacts/${id}`);
}

export function getConversations() {
  return apiFetch<Conversation[]>("/conversations");
}

export function getConversationsPage() {
  return apiFetchPage<Conversation>("/conversations");
}

export function getCalls(limit = 50) {
  return apiFetch<Call[]>(`/calls?limit=${limit}`, false);
}

export function getActiveCalls() {
  return apiFetch<Call[]>(`/calls?status=in-progress&limit=20`, false);
}

export function getConversation(id: string) {
  return apiFetch<Conversation>(`/conversations/${id}`);
}

export function getMessages(conversationId: string) {
  return apiFetch<Message[]>(`/conversations/${conversationId}/messages`);
}

export function getTasks() {
  return apiFetch<Task[]>("/tasks");
}

export function getTasksPage() {
  return apiFetchPage<Task>("/tasks");
}

export function getMembers() {
  return apiFetch<Member[]>("/members", false);
}

export function getTemplates() {
  return apiFetch<Template[]>("/templates");
}

export function getCampaigns() {
  return apiFetch<Campaign[]>("/campaigns");
}

export function getCampaign(id: string) {
  return apiFetch<Campaign>(`/campaigns/${id}`);
}

export function getCampaignRecipients(id: string) {
  return apiFetch<CampaignRecipient[]>(`/campaigns/${id}/recipients`, false);
}

export function getCampaignStats(id: string) {
  return apiFetch<CampaignStats>(`/dialler/campaigns/${id}/stats`, false);
}

export interface CampaignAnalytics {
  total_recipients: number;
  pending: number;
  sent: number;
  delivered: number;
  failed: number;
  dialling: number;
  exhausted: number;
  replies: number;
  reply_rate: number | null;
  calls_attempted: number;
  calls_connected: number;
  connect_rate: number | null;
  total_talk_seconds: number;
  dispositions: { code: string; count: number }[];
}

export function getCampaignAnalytics(id: string) {
  return apiFetch<CampaignAnalytics>(`/campaigns/${id}/analytics`, false);
}

export function getDNCList(orgId: string) {
  return apiFetch<DNCEntry[]>(`/organizations/${orgId}/dnc`, false);
}

export function getReports(days = 30, from?: string, to?: string, teamId?: string) {
  let qs =
    from || to
      ? `from_date=${from ?? ""}&to_date=${to ?? ""}`
      : `days=${days}`;
  if (teamId) qs += `&team_id=${teamId}`;
  return apiFetch<ReportsSummary>(`/reports/summary?${qs}`, false);
}

export interface AgentReportRow {
  user_id: string;
  full_name: string;
  calls_made: number;
  call_minutes: number;
  messages_sent: number;
  conversations_resolved: number;
  tasks_completed: number;
  tasks_open: number;
}

export interface PhoneNumbersList {
  items: { phone_number: string; channel_types: string[]; status: string }[];
}

export function getNumbers() {
  return apiFetch<PhoneNumbersList>("/numbers", false);
}

export interface TeamEntry {
  id: string;
  name: string;
  member_count: number;
}

export function getTeams() {
  return apiFetch<TeamEntry[]>("/teams", false);
}

export interface SLAReport {
  scope: string;
  considered: number;
  first_response_breached: number;
  first_response_at_risk: number;
  resolution_breached: number;
  resolution_at_risk: number;
}

export function getSLAReport(days = 30, teamId?: string) {
  const qs = teamId ? `days=${days}&team_id=${teamId}` : `days=${days}`;
  return apiFetch<SLAReport>(`/reports/sla?${qs}`, false);
}

export function getAgentReport(days = 30, teamId?: string) {
  const qs = teamId ? `days=${days}&team_id=${teamId}` : `days=${days}`;
  return apiFetch<AgentReportRow[]>(`/reports/agents?${qs}`, false);
}

export interface DashboardStats {
  open_conversations: number;
  tasks_due_today: number;
  calls_today: number;
  messages_today: number;
}

export function getDashboardStats() {
  return apiFetch<DashboardStats>("/dashboard/stats");
}

export function getMe() {
  return apiFetch<Me>("/auth/me", false).catch(() => null);
}

// ── Helpers ───────────────────────────────────────────────────────────────────

export function isToday(isoString: string): boolean {
  const d = new Date(isoString);
  const now = new Date();
  return (
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  );
}

export function formatTime(isoString: string | null): string {
  if (!isoString) return "";
  const d = new Date(isoString);
  return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });
}

export function formatDue(isoString: string | null): string {
  if (!isoString) return "No due date";
  const d = new Date(isoString);
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const tomorrowStart = new Date(todayStart.getTime() + 86_400_000);
  const time = d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });
  if (d >= todayStart && d < tomorrowStart) return `Today, ${time}`;
  if (d >= tomorrowStart && d < new Date(tomorrowStart.getTime() + 86_400_000))
    return `Tomorrow, ${time}`;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" }) + `, ${time}`;
}

export function initials(name: string): string {
  return name
    .split(" ")
    .map((w) => w[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
}
