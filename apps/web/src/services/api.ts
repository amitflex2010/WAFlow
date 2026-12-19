export type Membership = { tenant_id: string; name: string; role: string; status: string };
export type Me = {
  user: { id: string; email: string; full_name: string };
  active_tenant_id: string | null;
  memberships: Membership[];
  permissions: string[];
  is_platform_admin: boolean;
  must_change_password: boolean;
};
export type Tenant = { id: string; name: string; industry: string; status: string; timezone: string };
export type Member = { id: string; email: string; full_name: string; role: string; status: string };
export type Invitation = { id: string; email: string; role: string; expires_at: string };
export type WhatsAppDetails = { waba_id: string; phone_number_id: string; access_token: string };
export type NewTenant = {
  name: string;
  timezone: string;
  admin: { full_name: string; email: string; password: string };
  whatsapp?: WhatsAppDetails;
};
export type TenantDetail = {
  id: string;
  name: string;
  status: string;
  admin: { full_name: string; email: string; must_change_password: boolean } | null;
  whatsapp: { display_phone_number: string; connection_status: string } | null;
};

export type KnowledgeDocument = {
  id: string;
  filename: string;
  size_bytes: number;
  status: "processing" | "ready" | "failed";
  error_message: string | null;
  created_at: string;
};
export type Agent = {
  id: string;
  name: string;
  status: string;
  active_version: number | null;
  latest: { version: number; system_prompt: string; policy: { business_facts: string } };
};
export type AgentChanges = { system_prompt?: string; policy?: { business_facts: string }; status?: "inactive" };
export type TryResult = { action: string; reply_text: string | null; sources: string[] };
export type KeyStatus = { own_key: boolean; last4: string | null; last_error: string | null };

export type Staff = { id: string; name: string };
export type Conversation = {
  id: string;
  status: string;
  contact: { phone_e164: string | null; display_name: string | null };
  assignee: Staff | null;
  unread: number;
  handoff_reason: string | null;
  last_text: string | null;
};
export type ThreadMessage = {
  id: string;
  direction: "inbound" | "outbound";
  source: string;
  message_type: string;
  text_body: string | null;
  provider_status: string | null;
  error_code: string | null;
  created_at: string;
  sent_by: string | null;
};
export type ConversationDetail = Conversation & {
  messages: ThreadMessage[];
  total_messages: number;
  notes: { id: string; body: string; author: string | null; created_at: string }[];
  reply_blocked: string | null;
};

export type TenantUsage = {
  id: string;
  name: string;
  status: string;
  whatsapp_status: string | null;
  documents_ready: number;
  documents_failed: number;
  messages_in: number;
  messages_out: number;
  ai_replies: number;
  handoffs: number;
  chats_waiting: number;
  tokens_shared: number;
  tokens_own: number;
  failures: number;
  plan: string | null;
  plan_used: number;
  plan_limit: number | null;
  received_minor_units: number;
  unanswered: number;
  eval_tokens: number;
  estimated_cost: number | null;
};
export type FailedJob = {
  id: string;
  tenant_id: string;
  tenant_name: string;
  kind: "webhook" | "message" | "assistant" | "document";
  code: string;
  at: string;
};
export type Health = {
  database: boolean;
  queue_broker: boolean;
  workers: number;
  queues: Record<string, number>;
  events: Record<string, number>;
  outbound: Record<string, number>;
  runs: Record<string, number>;
  oldest_seconds: Record<string, number>;
};
export type WhatsAppAccount = { id: string; display_phone_number: string; connection_status: string };

export type Plan = {
  id: string;
  code: string;
  name: string;
  price_minor_units: number;
  included_ai_conversations: number | null;
  max_agents: number | null;
  active: boolean;
};
export type PlanChange = {
  name?: string;
  price_minor_units?: number;
  included_ai_conversations?: number | null;
  max_agents?: number | null;
  active?: boolean;
};
export type Payment = {
  id: string;
  receipt_number: number;
  amount_minor_units: number;
  months: number;
  method: string;
  reference: string;
  status: string;
  paid_at: string;
};
export type NewPayment = {
  plan_id: string;
  months: number;
  amount_minor_units: number;
  method: string;
  reference: string;
};
export type Billing = {
  status: "none" | "active" | "expired" | "cancelled";
  plan: Plan | null;
  period_end: string | null;
  used: number;
  limit: number | null;
  warning: "none" | "near" | "reached";
  whatsapp: { received: number; sent: number; templates: number };
  tokens: { shared: number; own: number };
  payments: Payment[];
};

export type UnansweredQuestion = { question: string; times: number; last_asked: string };
export type NewEvalCase = { question: string; expected: string; expected_document: string | null };
export type EvalCase = NewEvalCase & { id: string };
export type EvalRun = { id: string; status: string; model: string; top_k: number; created_at: string };
export type EvalResult = {
  id: string;
  question: string;
  expected: string;
  status: string;
  reply: string | null;
  excerpts: { filename: string; text: string }[];
  verdict: string | null;
  verdict_reason: string | null;
  override: string | null;
  error_code: string | null;
  passed: boolean | null;
};
export type EvalRunDetail = EvalRun & {
  summary: {
    cases: number;
    done: number;
    failed: number;
    passed: number;
    claim_answers: number;
    unsupported: number;
    unsupported_rate: number | null;
    dont_know: number;
    handoff_precision: number | null;
    handoff_recall: number | null;
    decline_accuracy: number | null;
    retrieval_cases: number;
    retrieval_hits: number;
    input_tokens: number;
    output_tokens: number;
    average_latency_ms: number | null;
  };
  results: EvalResult[];
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// A 401 from these is the answer itself, not an expired access token.
const NO_REFRESH = [
  "/auth/login",
  "/auth/change-password",
  "/auth/refresh",
  "/auth/forgot-password",
  "/auth/reset-password",
];
const RACE_WAIT_MS = 300;

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  // A form is sent as it is: the browser writes its content type, with the boundary.
  const json = body !== undefined && !(body instanceof FormData);
  try {
    return await fetch(`/api/v1${path}`, {
      method,
      headers: json ? { "Content-Type": "application/json" } : undefined,
      body: json ? JSON.stringify(body) : (body as FormData | undefined),
    });
  } catch {
    throw new ApiError(0, "Could not reach the server.");
  }
}

let refreshing: Promise<boolean> | null = null;

/** True when it is worth repeating the request. Everyone who expires together shares one attempt. */
function refresh(): Promise<boolean> {
  refreshing ??= (async () => {
    const response = await send("POST", "/auth/refresh");
    if (response.ok) return true;
    if (response.status !== 401) throw new ApiError(response.status, "Something went wrong. Try again.");
    const data = await response.json().catch(() => null);
    if (data?.code !== "refresh_raced") return false;
    // Another tab is refreshing: give its new cookies a moment to arrive.
    await new Promise((done) => setTimeout(done, RACE_WAIT_MS));
    return true;
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response = await send(method, path, body);
  if (response.status === 401 && !NO_REFRESH.includes(path) && (await refresh())) {
    response = await send(method, path, body);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const field = response.status === 422 ? data?.details?.[0] : undefined;
    const message = field ? `${field.field}: ${field.message}` : (data?.message ?? "Something went wrong. Try again.");
    throw new ApiError(response.status, message);
  }
  return data as T;
}

export const api = {
  me: () => request<Me>("GET", "/auth/me"),
  login: (email: string, password: string) => request<void>("POST", "/auth/login", { email, password }),
  logout: () => request<void>("POST", "/auth/logout"),
  forgotPassword: (email: string) => request<unknown>("POST", "/auth/forgot-password", { email }),
  resetPassword: (token: string, password: string) =>
    request<void>("POST", "/auth/reset-password", { token, password }),
  acceptInvitation: (input: { token: string; full_name?: string; password?: string }) =>
    request<void>("POST", "/auth/accept-invitation", input),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("POST", "/auth/change-password", { current_password, new_password }),
  tenants: () => request<TenantDetail[]>("GET", "/platform/tenants"),
  createTenant: (input: NewTenant) =>
    request<TenantDetail & { whatsapp_error: string | null }>("POST", "/platform/tenants", input),
  connectWhatsApp: (id: string, input: WhatsAppDetails) =>
    request<TenantDetail>("PUT", `/platform/tenants/${id}/whatsapp`, input),
  resetAdminPassword: (id: string, password: string) =>
    request<void>("POST", `/platform/tenants/${id}/admin-password`, { password }),
  documents: () => request<KnowledgeDocument[]>("GET", "/documents"),
  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<KnowledgeDocument>("POST", "/documents", form);
  },
  deleteDocument: (id: string) => request<void>("DELETE", `/documents/${id}`),
  reindexDocument: (id: string) => request<KnowledgeDocument>("POST", `/documents/${id}/reindex`),
  agents: () => request<Agent[]>("GET", "/agents"),
  createAgent: (input: AgentChanges & { name: string }) => request<Agent>("POST", "/agents", input),
  updateAgent: (id: string, changes: AgentChanges) => request<Agent>("PATCH", `/agents/${id}`, changes),
  activateAgent: (id: string) => request<Agent>("POST", `/agents/${id}/activate`, {}),
  tryAgent: (id: string, message: string) => request<TryResult>("POST", `/agents/${id}/test`, { message }),
  modelKey: () => request<KeyStatus>("GET", "/llm-key"),
  saveModelKey: (key: string) => request<KeyStatus>("PUT", "/llm-key", { key }),
  removeModelKey: () => request<void>("DELETE", "/llm-key"),
  conversations: (filters: Record<string, string>) =>
    request<Conversation[]>("GET", `/conversations?${new URLSearchParams(filters)}`),
  conversation: (id: string, limit: number) =>
    request<ConversationDetail>("GET", `/conversations/${id}?limit=${limit}`),
  staff: () => request<Staff[]>("GET", "/conversations/staff"),
  reply: (id: string, text: string) => request<unknown>("POST", `/conversations/${id}/reply`, { text }),
  assign: (id: string, user_id: string | null) => request<unknown>("POST", `/conversations/${id}/assign`, { user_id }),
  takeOver: (id: string) => request<unknown>("POST", `/conversations/${id}/handoff`),
  resumeAssistant: (id: string) => request<unknown>("POST", `/conversations/${id}/resume-ai`),
  resolve: (id: string) => request<unknown>("POST", `/conversations/${id}/resolve`),
  markRead: (id: string) => request<void>("POST", `/conversations/${id}/read`),
  addNote: (id: string, body: string) => request<unknown>("POST", `/conversations/${id}/notes`, { body }),
  platformUsage: (days: number) =>
    request<{ tenants: TenantUsage[]; received_minor_units: number; cost_currency: string }>(
      "GET",
      `/platform/usage?days=${days}`,
    ),
  failedJobs: () => request<FailedJob[]>("GET", "/platform/jobs/failed"),
  platformHealth: () => request<Health>("GET", "/platform/health"),
  setTenantStatus: (id: string, status: "active" | "suspended", reason: string) =>
    request<unknown>("PATCH", `/platform/tenants/${id}/status`, { status, reason }),
  disconnectWhatsApp: (id: string) => request<void>("DELETE", `/platform/tenants/${id}/whatsapp`),
  whatsappAccounts: () => request<WhatsAppAccount[]>("GET", "/whatsapp/accounts"),
  billing: () => request<Billing>("GET", "/billing"),
  plans: () => request<Plan[]>("GET", "/platform/plans"),
  createPlan: (plan: PlanChange & { code: string }) => request<Plan>("POST", "/platform/plans", plan),
  changePlan: (id: string, change: PlanChange) => request<Plan>("PATCH", `/platform/plans/${id}`, change),
  tenantBilling: (id: string) => request<Billing>("GET", `/platform/tenants/${id}/billing`),
  recordPayment: (id: string, payment: NewPayment) =>
    request<Payment>("POST", `/platform/tenants/${id}/payments`, payment),
  refundPayment: (id: string, paymentId: string) =>
    request<void>("POST", `/platform/tenants/${id}/payments/${paymentId}/refund`),
  cancelPlan: (id: string) => request<void>("POST", `/platform/tenants/${id}/subscription/cancel`),
  unanswered: () => request<UnansweredQuestion[]>("GET", "/knowledge/unanswered"),
  dismissQuestion: (question: string) => request<void>("POST", "/knowledge/unanswered/dismiss", { question }),
  evalCases: (id: string) => request<EvalCase[]>("GET", `/platform/tenants/${id}/evals/cases`),
  addEvalCase: (id: string, added: NewEvalCase) =>
    request<EvalCase>("POST", `/platform/tenants/${id}/evals/cases`, added),
  deleteEvalCase: (id: string, caseId: string) =>
    request<void>("DELETE", `/platform/tenants/${id}/evals/cases/${caseId}`),
  evalRuns: (id: string) => request<EvalRun[]>("GET", `/platform/tenants/${id}/evals/runs`),
  startEval: (id: string) => request<EvalRun>("POST", `/platform/tenants/${id}/evals/runs`),
  evalRun: (id: string, runId: string) => request<EvalRunDetail>("GET", `/platform/tenants/${id}/evals/runs/${runId}`),
  overrule: (id: string, runId: string, resultId: string, verdict: string | null) =>
    request<void>("PUT", `/platform/tenants/${id}/evals/runs/${runId}/results/${resultId}/verdict`, { verdict }),
  switchTenant: (tenant_id: string) => request<void>("PUT", "/auth/active-tenant", { tenant_id }),
  tenant: () => request<Tenant>("GET", "/tenant"),
  updateTenant: (changes: { name: string; timezone: string }) => request<Tenant>("PATCH", "/tenant", changes),
  members: () => request<Member[]>("GET", "/tenant/members"),
  changeRole: (id: string, role: string) => request<Member>("PATCH", `/tenant/members/${id}`, { role }),
  removeMember: (id: string) => request<void>("DELETE", `/tenant/members/${id}`),
  invitations: () => request<Invitation[]>("GET", "/tenant/invitations"),
  invite: (email: string, role: string) => request<Invitation>("POST", "/tenant/invitations", { email, role }),
  revokeInvitation: (id: string) => request<void>("DELETE", `/tenant/invitations/${id}`),
};
