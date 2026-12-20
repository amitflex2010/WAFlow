import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status });
}

const me = (changes: object = {}) => ({
  user: { id: "u1", email: "root@example.com", full_name: "Root" },
  active_tenant_id: null,
  memberships: [],
  permissions: [],
  is_platform_admin: true,
  must_change_password: false,
  ...changes,
});

const starter = {
  id: "p1",
  code: "starter",
  name: "Starter",
  price_minor_units: 299900,
  currency: "INR",
  included_ai_conversations: 500,
  max_agents: 1,
  active: true,
};

const billing = (changes: object = {}) => ({
  status: "active",
  plan: starter,
  period_end: "2027-01-20T00:00:00Z",
  window_start: "2026-12-20T00:00:00Z",
  window_end: "2027-01-20T00:00:00Z",
  used: 12,
  limit: 500,
  warning: "none",
  whatsapp: { received: 30, sent: 28, templates: 2 },
  tokens: { shared: 4321, own: 0 },
  payments: [
    {
      id: "pay1",
      receipt_number: 7,
      amount_minor_units: 299900,
      currency: "INR",
      months: 1,
      method: "upi",
      reference: "UPI-1",
      status: "paid",
      paid_at: "2026-12-20T00:00:00Z",
    },
  ],
  ...changes,
});

const shop = { id: "t1", name: "Corner Shop", status: "active", admin: null, whatsapp: null };

type Routes = Record<string, (body: unknown) => Response>;

function server(routes: Routes = {}, who: object = me()) {
  const all: Routes = {
    "GET /auth/me": () => reply(200, who),
    "GET /platform/tenants": () => reply(200, [shop]),
    "GET /platform/plans": () => reply(200, [starter]),
    ...routes,
  };
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const route = all[`${init?.method ?? "GET"} ${url.replace("/api/v1", "")}`];
    return route ? route(init?.body && JSON.parse(String(init.body))) : reply(404, { message: "no route" });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

const sent = (fetch: ReturnType<typeof server>, method: string, path: string) => {
  const found = fetch.mock.calls.find(([url, init]) => url === `/api/v1${path}` && init?.method === method)?.[1];
  return found && JSON.parse(String(found.body ?? "null"));
};

const owner = me({
  is_platform_admin: false,
  active_tenant_id: "t1",
  permissions: ["tenant.read", "billing.read"],
  memberships: [{ tenant_id: "t1", name: "Corner Shop", role: "owner", status: "active" }],
});

async function business(found: object) {
  window.history.pushState({}, "", "/");
  server(
    {
      "GET /tenant": () => reply(200, { id: "t1", name: "Corner Shop", status: "active", timezone: "Asia/Kolkata" }),
      "GET /billing": () => reply(200, found),
    },
    owner,
  );
  render(<App />);
  return within(await screen.findByRole("region", { name: "Plan and usage" }));
}

beforeEach(() => window.history.pushState({}, "", "/admin"));

test("a business sees its plan, what it has used and its receipts", async () => {
  const section = await business(billing());

  expect(await section.findByText("Starter, ₹2,999 a month")).toBeTruthy();
  expect(section.getByText("12 of 500 AI conversations used this month")).toBeTruthy();
  const meter = section.getByRole("progressbar", { name: "AI conversations used" });
  expect([meter.getAttribute("value"), meter.getAttribute("max")]).toEqual(["12", "500"]);
  for (const [label, value] of [
    ["Messages received", "30"],
    ["Messages sent", "28"],
    ["Templates sent", "2"],
    ["Tokens on the shared key", "4,321"],
    ["Tokens on your own key", "0"],
  ])
    expect(section.getByText(label).nextElementSibling?.textContent).toBe(value);
  expect(section.getByText(/Receipt 7/).textContent).toContain("₹2,999");
  expect(section.queryByRole("alert")).toBeNull();
});

test.each([
  [{ warning: "near", used: 420 }, "Most of this month's AI conversations are used."],
  [{ warning: "reached", used: 500 }, "The limit is reached. New chats wait for your team in the inbox."],
  [{ status: "expired", warning: "reached", limit: 0 }, "Your plan has ended. New chats wait for your team."],
])("a business is warned: %o", async (changes, words) => {
  const section = await business(billing(changes));

  expect((await section.findByRole("alert")).textContent).toBe(words);
});

test("a business without a plan is told there is no limit", async () => {
  const section = await business(billing({ status: "none", plan: null, limit: null, payments: [] }));

  expect(await section.findByText("No plan yet, so there is no limit.")).toBeTruthy();
  expect(section.getByText("12 AI conversations used this month")).toBeTruthy();
});

async function payments(found: object, extra: Routes = {}) {
  const fetch = server({ "GET /platform/tenants/t1/billing": () => reply(200, found), ...extra });
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByText("Plan and payments"));
  return { fetch, user };
}

test("the super admin records a payment in rupees", async () => {
  const { fetch, user } = await payments(billing({ status: "none", plan: null, limit: null, payments: [] }), {
    "POST /platform/tenants/t1/payments": () => reply(201),
  });

  expect(await screen.findByText("Tokens on their own key")).toBeTruthy();
  await user.selectOptions(await screen.findByLabelText("Plan"), "p1");
  await user.clear(screen.getByLabelText("Months"));
  await user.type(screen.getByLabelText("Months"), "3");
  await user.type(screen.getByLabelText("Amount received (₹)"), "8997");
  await user.type(screen.getByLabelText("Reference"), "UPI-9");
  await user.click(screen.getByRole("button", { name: "Record payment" }));

  await screen.findByText("Payment recorded.");
  expect(sent(fetch, "POST", "/platform/tenants/t1/payments")).toEqual({
    plan_id: "p1",
    months: 3,
    amount_minor_units: 899700,
    method: "upi",
    reference: "UPI-9",
  });
});

test("refunding and cancelling ask first", async () => {
  const { fetch, user } = await payments(billing(), {
    "POST /platform/tenants/t1/payments/pay1/refund": () => reply(204),
    "POST /platform/tenants/t1/subscription/cancel": () => reply(204),
  });

  await user.click(await screen.findByText("Refund receipt 7"));
  expect(sent(fetch, "POST", "/platform/tenants/t1/payments/pay1/refund")).toBeUndefined();
  await user.click(screen.getByRole("button", { name: "Yes, mark refunded" }));
  await screen.findByText("Marked as refunded.");
  await user.click(screen.getByText("Cancel this plan"));
  await user.click(screen.getByRole("button", { name: "Yes, cancel the plan" }));

  await screen.findByText("Plan cancelled.");
});

test("the super admin changes a plan's price and limits", async () => {
  const fetch = server({ "PATCH /platform/plans/p1": () => reply(200, starter) });
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: "Plans" }));
  const row = within((await screen.findByRole("heading", { name: "Starter" })).closest("li") as HTMLElement);
  await user.click(row.getByText("Change"));

  await user.clear(row.getByLabelText("Price a month (₹)"));
  await user.type(row.getByLabelText("Price a month (₹)"), "3499");
  await user.clear(row.getByLabelText("Agents (empty for no limit)"));
  await user.click(row.getByRole("button", { name: "Save plan" }));

  await screen.findByText("Plan saved.");
  expect(sent(fetch, "PATCH", "/platform/plans/p1")).toEqual({
    name: "Starter",
    price_minor_units: 349900,
    included_ai_conversations: 500,
    max_agents: null,
  });
});

test("the overview shows each plan and the money received", async () => {
  server({
    "GET /platform/usage?days=30": () =>
      reply(200, {
        days: 30,
        received_minor_units: 599800,
        tenants: [
          {
            id: "t1",
            name: "Corner Shop",
            status: "active",
            whatsapp_status: null,
            documents_ready: 0,
            documents_failed: 0,
            messages_in: 0,
            messages_out: 0,
            ai_replies: 0,
            handoffs: 0,
            chats_waiting: 0,
            tokens_shared: 0,
            tokens_own: 0,
            failures: 0,
            plan: "Starter",
            plan_used: 12,
            plan_limit: 500,
            received_minor_units: 599800,
            unanswered: 0,
            eval_tokens: 0,
            estimated_cost: null,
          },
        ],
      }),
  });
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: "Overview" }));

  expect(await screen.findByText("Received in this period: ₹5,998")).toBeTruthy();
  expect(screen.getByText("Starter: 12 of 500 AI conversations")).toBeTruthy();
});
