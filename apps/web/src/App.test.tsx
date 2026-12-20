import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status });
}

const tenant = { id: "t1", name: "Asha Salon", industry: "salon", status: "active", timezone: "Asia/Kolkata" };
const me = (permissions: string[]) => ({
  user: { id: "u1", email: "asha@example.com", full_name: "Asha" },
  active_tenant_id: "t1",
  memberships: [{ tenant_id: "t1", name: "Asha Salon", role: "owner", status: "active" }],
  permissions,
  is_platform_admin: false,
  must_change_password: false,
});

function server(routes: Record<string, () => Response>) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const route = routes[`${init?.method ?? "GET"} ${url.replace("/api/v1", "")}`];
    return route ? route() : reply(401, { code: "unauthenticated", message: "Sign in to continue." });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

const workspace = (permissions: string[]) => ({
  "GET /auth/me": () => reply(200, me(permissions)),
  "GET /tenant": () => reply(200, tenant),
  "GET /tenant/members": () =>
    reply(200, [{ id: "m1", email: "asha@example.com", full_name: "Asha", role: "owner", status: "active" }]),
  "GET /tenant/invitations": () => reply(200, []),
});

beforeEach(() => window.history.pushState({}, "", "/"));

test("signing in opens the workspace", async () => {
  let signedIn = false;
  server({
    ...workspace(["tenant.read"]),
    "GET /auth/me": () => (signedIn ? reply(200, me(["tenant.read"])) : reply(401, { code: "unauthenticated" })),
    "POST /auth/login": () => {
      signedIn = true;
      return reply(204);
    },
  });
  render(<App />);
  const user = userEvent.setup();

  await user.type(await screen.findByLabelText("Email"), "asha@example.com");
  await user.type(screen.getByLabelText("Password"), "correct horse battery");
  await user.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByRole("heading", { name: "Asha Salon" })).toBeTruthy();
});

test("there is no way to sign yourself up", async () => {
  server({});
  render(<App />);

  expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /create/i })).toBeNull();
});

test("team controls appear only for people who manage members", async () => {
  server(workspace(["tenant.read", "members.read"]));
  render(<App />);

  expect(await screen.findByText("asha@example.com")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Send invitation" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Save business" })).toBeNull();
});

test("an owner can invite and sees the confirmation", async () => {
  server({
    ...workspace(["tenant.read", "members.read", "members.manage"]),
    "POST /tenant/invitations": () => reply(201, {}),
  });
  render(<App />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Team" }));
  await user.type(screen.getByLabelText("Invite by email"), "ravi@example.com");
  await user.click(screen.getByRole("button", { name: "Send invitation" }));

  expect(await screen.findByText("Invitation sent to ravi@example.com.")).toBeTruthy();
});

test("the workspace is split into tabs, so only one part shows at a time", async () => {
  server(workspace(["tenant.read", "tenant.update", "members.read"]));
  render(<App />);
  const user = userEvent.setup();

  expect(await screen.findByRole("button", { name: "Team" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Documents" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Settings" }));

  expect(screen.getByRole("button", { name: "Save business" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Team" })).toBeNull();
});

test("a login for one business is offered no business picker", async () => {
  server(workspace(["tenant.read"]));
  render(<App />);

  expect(await screen.findByRole("heading", { name: "Asha Salon" })).toBeTruthy();
  expect(screen.queryByRole("combobox", { name: "Business" })).toBeNull();
});

test("someone invited into two businesses can still move between them", async () => {
  const two = me(["tenant.read"]);
  two.memberships.push({ tenant_id: "t2", name: "Ravi Bakery", role: "agent", status: "active" });
  server({ ...workspace(["tenant.read"]), "GET /auth/me": () => reply(200, two) });
  render(<App />);

  expect(await screen.findByRole("combobox", { name: "Business" })).toBeTruthy();
});

test("a fault is shown as a fault, not as signed out", async () => {
  server({ "GET /auth/me": () => reply(502) });
  render(<App />);

  expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Sign in" })).toBeNull();
});

test("a reset link opens the new password screen and confirms", async () => {
  window.history.pushState({}, "", "/reset-password?token=abc");
  const fetch = server({ "POST /auth/reset-password": () => reply(204) });
  render(<App />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("New password"), "a brand new passphrase");
  await user.click(screen.getByRole("button", { name: "Save password" }));

  expect(await screen.findByText("Password changed. You can sign in now.")).toBeTruthy();
  await waitFor(() => expect(fetch).toHaveBeenCalled());
});
