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

const shop = {
  id: "t1",
  name: "Corner Shop",
  status: "active",
  admin: { full_name: "Owner", email: "owner@shop.example", must_change_password: true },
  whatsapp: null,
};

function server(routes: Record<string, () => Response>) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const route = routes[`${init?.method ?? "GET"} ${url.replace("/api/v1", "")}`];
    return route ? route() : reply(401, { code: "unauthenticated" });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

const console_ = (extra: Record<string, () => Response> = {}) =>
  server({ "GET /auth/me": () => reply(200, me()), "GET /platform/tenants": () => reply(200, [shop]), ...extra });

const sent = (fetch: ReturnType<typeof server>, method: string, path: string) =>
  JSON.parse(
    String(fetch.mock.calls.find(([url, init]) => url === `/api/v1${path}` && init?.method === method)?.[1]?.body),
  );

async function fillTenant(user: ReturnType<typeof userEvent.setup>) {
  const form = within(await screen.findByRole("region", { name: "Add a tenant" }));
  await user.type(form.getByLabelText("Business name"), "New Shop");
  await user.type(form.getByLabelText("Admin name"), "Nia");
  await user.type(form.getByLabelText("Admin email"), "nia@example.com");
  await user.type(form.getByLabelText("Temporary password"), "temporary passphrase");
  return form;
}

beforeEach(() => window.history.pushState({}, "", "/"));

test("a super admin with no business lands on the tenant list", async () => {
  console_();
  render(<App />);

  expect(await screen.findByRole("heading", { name: "Super admin" })).toBeTruthy();
  expect(await screen.findByText("Corner Shop")).toBeTruthy();
  expect(screen.getByText("WhatsApp not connected")).toBeTruthy();
});

test("adding a tenant without WhatsApp leaves it out", async () => {
  const fetch = console_({ "POST /platform/tenants": () => reply(201, { ...shop, whatsapp_error: null }) });
  render(<App />);
  const user = userEvent.setup();
  const form = await fillTenant(user);

  await user.click(form.getByRole("button", { name: "Create tenant" }));

  expect(await screen.findByText("Tenant created.")).toBeTruthy();
  const body = sent(fetch, "POST", "/platform/tenants");
  expect(body.admin).toEqual({ full_name: "Nia", email: "nia@example.com", password: "temporary passphrase" });
  expect(body.name).toBe("New Shop");
  expect("whatsapp" in body).toBe(false);
});

test("a WhatsApp refusal is shown with the tenant still created", async () => {
  const fetch = console_({
    "POST /platform/tenants": () => reply(201, { ...shop, whatsapp_error: "Meta rejected the access token." }),
  });
  render(<App />);
  const user = userEvent.setup();
  const form = await fillTenant(user);
  await user.type(form.getByLabelText("WhatsApp business account ID"), "900");
  await user.type(form.getByLabelText("Phone number ID"), "111");
  await user.type(form.getByLabelText("Access token"), "tok");

  await user.click(form.getByRole("button", { name: "Create tenant" }));

  expect((await screen.findByRole("alert")).textContent).toContain("Meta rejected the access token.");
  expect(sent(fetch, "POST", "/platform/tenants").whatsapp).toEqual({
    waba_id: "900",
    phone_number_id: "111",
    access_token: "tok",
  });
});

test("secrets are typed into hidden fields", async () => {
  console_();
  render(<App />);
  const form = within(await screen.findByRole("region", { name: "Add a tenant" }));

  for (const label of ["Temporary password", "Access token"])
    expect(form.getByLabelText(label).getAttribute("type")).toBe("password");
});

test("someone who is not a super admin is refused at /admin", async () => {
  window.history.pushState({}, "", "/admin");
  const fetch = server({ "GET /auth/me": () => reply(200, me({ is_platform_admin: false })) });
  render(<App />);

  expect(await screen.findByText("This page is for the super admin.")).toBeTruthy();
  expect(fetch.mock.calls.some(([url]) => url === "/api/v1/platform/tenants")).toBe(false);
});

test("a temporary password must be changed before anything else", async () => {
  let changed = false;
  const fetch = server({
    "GET /auth/me": () => reply(200, me({ must_change_password: !changed })),
    "GET /platform/tenants": () => reply(200, []),
    "POST /auth/change-password": () => {
      changed = true;
      return reply(204);
    },
  });
  render(<App />);
  const user = userEvent.setup();

  await user.type(await screen.findByLabelText("Current password"), "temporary passphrase");
  expect(screen.queryByRole("heading", { name: "Super admin" })).toBeNull();
  await user.type(screen.getByLabelText("New password"), "my own new passphrase");
  await user.click(screen.getByRole("button", { name: "Change password" }));

  expect(await screen.findByRole("heading", { name: "Super admin" })).toBeTruthy();
  expect(sent(fetch, "POST", "/auth/change-password")).toEqual({
    current_password: "temporary passphrase",
    new_password: "my own new passphrase",
  });
});
