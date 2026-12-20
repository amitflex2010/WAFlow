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

const shop = (changes: object = {}) => ({
  id: "t1",
  name: "Corner Shop",
  status: "active",
  admin: null,
  whatsapp: {
    waba_id: "900",
    phone_number_id: "111",
    display_phone_number: "+1 555 0100",
    connection_status: "connected",
  },
  ...changes,
});

const usage = {
  days: 30,
  received_minor_units: 0,
  cost_currency: "USD",
  tenants: [
    {
      id: "t1",
      name: "Corner Shop",
      status: "active",
      whatsapp_status: "connected",
      documents_ready: 2,
      documents_failed: 1,
      messages_in: 12,
      messages_out: 11,
      ai_replies: 9,
      handoffs: 2,
      chats_waiting: 1,
      tokens_shared: 4321,
      tokens_own: 0,
      failures: 3,
      plan: null,
      plan_used: 0,
      plan_limit: null,
      received_minor_units: 0,
      unanswered: 0,
      eval_tokens: 0,
      estimated_cost: 1.2345,
    },
  ],
};

type Routes = Record<string, (body: unknown) => Response>;

function server(routes: Routes = {}, who: object = me()) {
  const all: Routes = {
    "GET /auth/me": () => reply(200, who),
    "GET /platform/tenants": () => reply(200, [shop()]),
    ...routes,
  };
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const route = all[`${init?.method ?? "GET"} ${url.replace("/api/v1", "")}`];
    return route ? route(init?.body && JSON.parse(String(init.body))) : reply(404, { message: "no route" });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

const call = (fetch: ReturnType<typeof server>, method: string, path: string) =>
  fetch.mock.calls.find(([url, init]) => url === `/api/v1${path}` && init?.method === method)?.[1];

async function view(name: string) {
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name }));
  return user;
}

beforeEach(() => window.history.pushState({}, "", "/admin"));

test("the overview shows each business's numbers and can change the period", async () => {
  server({
    "GET /platform/usage?days=30": () => reply(200, usage),
    "GET /platform/usage?days=7": () => reply(200, { days: 7, received_minor_units: 0, tenants: [] }),
  });
  const user = await view("Overview");

  const row = within((await screen.findByRole("heading", { name: "Corner Shop" })).closest("li") as HTMLElement);
  const figure = (label: string) => row.getByText(label).nextElementSibling?.textContent;
  for (const [label, value] of [
    ["Received", "12"],
    ["Sent", "11"],
    ["By the assistant", "9"],
    ["Handed over", "2"],
    ["Waiting now", "1"],
    ["Documents ready", "2"],
    ["Documents failed", "1"],
    ["Tokens on the shared key", "4,321"],
    ["Tokens on their own key", "0"],
    ["Failures", "3"],
  ])
    expect(figure(label)).toBe(value);
  expect(row.getByRole("img", { name: "Active" })).toBeTruthy();
  expect(row.getByRole("img", { name: "WhatsApp connected" })).toBeTruthy();
  expect(row.getByText("Model cost about 1.23 USD on the shared key")).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Period"), "7");

  expect(await screen.findByText("No businesses yet.")).toBeTruthy();
});

test("failed jobs are listed, and an empty list says so", async () => {
  let jobs: object[] = [
    {
      id: "j1",
      tenant_id: "t1",
      tenant_name: "Corner Shop",
      kind: "message",
      code: "131026",
      at: "2026-12-20T10:00:00Z",
    },
  ];
  server({ "GET /platform/jobs/failed": () => reply(200, jobs) });
  const user = await view("Failed jobs");

  const table = within(await screen.findByRole("table", { name: "Failed jobs" }));
  expect(table.getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
    "Business",
    "What failed",
    "Error code",
    "When",
  ]);
  expect(table.getByText("Sending a message")).toBeTruthy();
  expect(table.getByText("131026")).toBeTruthy();
  jobs = [];
  await user.click(screen.getByRole("button", { name: "Refresh" }));

  expect(await screen.findByText("Nothing has failed in the last 30 days.")).toBeTruthy();
});

test("health shows what is up, what is down and what is waiting", async () => {
  server({
    "GET /platform/health": () =>
      reply(200, {
        database: true,
        queue_broker: false,
        workers: 0,
        queues: {},
        events: { unresolved: 2 },
        outbound: { queued: 4 },
        runs: { succeeded: 6 },
        oldest_seconds: { outbound: 720, runs: 0 },
      }),
  });
  await view("Health");

  expect(await screen.findByText("Database: up")).toBeTruthy();
  expect(screen.getByText("Queue: down")).toBeTruthy();
  expect(screen.getByText("Workers: none answering")).toBeTruthy();
  const figure = (label: string) => screen.getByText(label).nextElementSibling?.textContent;
  expect(figure("Not matched to a business")).toBe("2");
  expect(figure("Waiting to send")).toBe("4");
  expect(figure("Succeeded")).toBe("6");
  expect(screen.getByText("Outgoing messages: 12 minutes")).toBeTruthy();
  expect(screen.queryByText(/Assistant answers: 0/)).toBeNull();
});

test("a view that cannot load says why", async () => {
  server({ "GET /platform/health": () => reply(500, { message: "Something went wrong. Try again." }) });
  await view("Health");

  expect(await screen.findByText("Something went wrong. Try again.")).toBeTruthy();
});

test("suspending and reactivating need a reason", async () => {
  let status = "active";
  const fetch = server({
    "GET /platform/tenants": () => reply(200, [shop({ status })]),
    "PATCH /platform/tenants/t1/status": (body) => {
      status = (body as { status: string }).status;
      return reply(200, shop({ status }));
    },
  });
  render(<App />);
  const user = userEvent.setup();

  await user.click(await screen.findByText("Suspend this business"));
  await user.type(screen.getByLabelText("Reason"), "unpaid");
  await user.click(screen.getByRole("button", { name: "Suspend" }));

  expect(await screen.findByText("Reactivate this business")).toBeTruthy();
  expect(JSON.parse(String(call(fetch, "PATCH", "/platform/tenants/t1/status")?.body))).toEqual({
    status: "suspended",
    reason: "unpaid",
  });
});

test("disconnecting a number asks first", async () => {
  let number: object | null = shop().whatsapp;
  const fetch = server({
    "GET /platform/tenants": () => reply(200, [shop({ whatsapp: number })]),
    "DELETE /platform/tenants/t1/whatsapp": () => {
      number = null;
      return reply(204);
    },
  });
  render(<App />);
  const user = userEvent.setup();

  await user.click(await screen.findByText("Disconnect WhatsApp"));
  expect(call(fetch, "DELETE", "/platform/tenants/t1/whatsapp")).toBeUndefined();
  await user.click(screen.getByRole("button", { name: "Yes, disconnect" }));

  expect(await screen.findByText("WhatsApp not connected")).toBeTruthy();
});

const owner = me({
  is_platform_admin: false,
  active_tenant_id: "t1",
  permissions: ["tenant.read", "whatsapp.read"],
  memberships: [{ tenant_id: "t1", name: "Corner Shop", role: "owner", status: "active" }],
});

test.each([
  ["connected", "WhatsApp connected"],
  ["token_invalid", "Meta rejected the access token. Ask the platform operator to reconnect the number."],
])("a business sees its number is %s", async (connection_status, words) => {
  window.history.pushState({}, "", "/");
  server(
    {
      "GET /tenant": () => reply(200, { id: "t1", name: "Corner Shop", status: "active", timezone: "Asia/Kolkata" }),
      "GET /whatsapp/accounts": () =>
        reply(200, [{ id: "a1", display_phone_number: "+1 555 0100", connection_status, business_name: "Corner" }]),
    },
    owner,
  );
  render(<App />);

  const section = within(await screen.findByRole("region", { name: "WhatsApp" }));
  expect(await section.findByText("+1 555 0100")).toBeTruthy();
  const shown =
    connection_status === "connected" ? section.getByRole("img", { name: words }) : section.getByText(words);
  expect(shown).toBeTruthy();
});

test("a tenant owner never sees the platform page", async () => {
  server({}, owner);
  render(<App />);

  expect(await screen.findByText("This page is for the super admin.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Health" })).toBeNull();
});

test("a business without a number is told so", async () => {
  window.history.pushState({}, "", "/");
  server(
    {
      "GET /tenant": () => reply(200, { id: "t1", name: "Corner Shop", status: "active", timezone: "Asia/Kolkata" }),
      "GET /whatsapp/accounts": () => reply(200, []),
    },
    owner,
  );
  render(<App />);

  expect(await screen.findByText("No number is connected yet.")).toBeTruthy();
});
