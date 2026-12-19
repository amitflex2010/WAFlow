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
  try {
    return await fetch(`/api/v1${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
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
