import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status });
}

const me = (permissions: string[]) => ({
  user: { id: "u1", email: "asha@example.com", full_name: "Asha" },
  active_tenant_id: "t1",
  memberships: [{ tenant_id: "t1", name: "Asha Studio", role: "owner", status: "active" }],
  permissions,
  is_platform_admin: false,
  must_change_password: false,
});
const tenant = { id: "t1", name: "Asha Studio", industry: "general", status: "active", timezone: "Asia/Kolkata" };
const ALL = ["tenant.read", "knowledge.read", "knowledge.manage", "agents.read", "agents.manage"];

const document_ = (changes: object = {}) => ({
  id: "d1",
  filename: "prices.pdf",
  size_bytes: 2048,
  status: "ready",
  error_message: null,
  created_at: "2026-12-19T10:00:00Z",
  ...changes,
});

const agent = (changes: object = {}) => ({
  id: "a1",
  name: "Help desk",
  status: "draft",
  active_version: null,
  latest: { version: 1, system_prompt: "Be kind.", policy: { business_facts: "Open daily." } },
  ...changes,
});

function server(routes: Record<string, () => Response>, permissions = ALL) {
  const all: Record<string, () => Response> = {
    "GET /auth/me": () => reply(200, me(permissions)),
    "GET /tenant": () => reply(200, tenant),
    "GET /documents": () => reply(200, []),
    "GET /agents": () => reply(200, []),
    "GET /llm-key": () => reply(200, { own_key: false, last4: null, last_error: null }),
    ...routes,
  };
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const route = all[`${init?.method ?? "GET"} ${url.replace("/api/v1", "")}`];
    return route ? route() : reply(404, { message: "no route" });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

const call = (fetch: ReturnType<typeof server>, method: string, path: string) =>
  fetch.mock.calls.find(([url, init]) => url === `/api/v1${path}` && init?.method === method)?.[1];

const TABS: Record<string, string> = { Documents: "Documents", Assistant: "Assistant", "OpenAI key": "Assistant" };

async function section(name: string) {
  await userEvent.click(await screen.findByRole("button", { name: TABS[name] }));
  return within(await screen.findByRole("region", { name }));
}

beforeEach(() => window.history.pushState({}, "", "/"));

test("an uploaded file is sent and its progress followed", async () => {
  let listed: object[] = [];
  let ready = false;
  const fetch = server({
    "GET /documents": () => {
      const now = listed.map((d) => (ready ? { ...d, status: "ready" } : d));
      ready = true;
      return reply(200, now);
    },
    "POST /documents": () => {
      listed = [document_({ status: "processing" })];
      ready = false;
      return reply(201, listed[0]);
    },
  });
  render(<App />);
  const user = userEvent.setup();
  const documents = await section("Documents");

  await user.upload(documents.getByLabelText("Choose a file"), new File(["hello"], "prices.pdf"));
  await user.click(documents.getByRole("button", { name: "Upload" }));

  expect(await documents.findByText("Reading…")).toBeTruthy();
  expect(await documents.findByText("Ready", {}, { timeout: 6000 })).toBeTruthy();
  const body = call(fetch, "POST", "/documents")?.body as FormData;
  expect((body.get("file") as File).name).toBe("prices.pdf");
  expect(call(fetch, "POST", "/documents")?.headers).toBeUndefined();
}, 10000);

test("a chosen or dropped file is named before it is uploaded", async () => {
  server({});
  render(<App />);
  const user = userEvent.setup();
  const documents = await section("Documents");
  const input = documents.getByLabelText("Choose a file");

  await user.upload(input, new File(["a"], "menu.pdf"));
  expect(documents.getByText("menu.pdf")).toBeTruthy();

  fireEvent.drop(input, { dataTransfer: { files: [new File(["b"], "hours.txt")] } });
  expect(documents.getByText("hours.txt")).toBeTruthy();
});

test("a failed document says why and can be indexed again or deleted", async () => {
  const fetch = server({
    "GET /documents": () => reply(200, [document_({ status: "failed", error_message: "No readable text." })]),
    "POST /documents/d1/reindex": () => reply(200, document_()),
    "DELETE /documents/d1": () => reply(204),
  });
  render(<App />);
  const user = userEvent.setup();
  const documents = await section("Documents");

  expect(await documents.findByText("Failed: No readable text.")).toBeTruthy();
  await user.click(documents.getByRole("button", { name: "Index prices.pdf again" }));
  await user.click(documents.getByRole("button", { name: "Delete prices.pdf" }));

  await waitFor(() => expect(call(fetch, "DELETE", "/documents/d1")).toBeTruthy());
  expect(call(fetch, "POST", "/documents/d1/reindex")).toBeTruthy();
});

test("a ready document is not offered for indexing again, which would take it out of answers", async () => {
  server({ "GET /documents": () => reply(200, [document_()]) });
  render(<App />);
  const documents = await section("Documents");

  expect(await documents.findByText("Ready")).toBeTruthy();
  expect(documents.queryByRole("button", { name: /again/ })).toBeNull();
});

test("the first save creates the assistant", async () => {
  let agents: object[] = [];
  const fetch = server({
    "GET /agents": () => reply(200, agents),
    "POST /agents": () => {
      agents = [agent()];
      return reply(201, agents[0]);
    },
  });
  render(<App />);
  const user = userEvent.setup();
  const assistant = await section("Assistant");

  await user.type(await assistant.findByLabelText("Extra facts"), "Open daily.");
  await user.click(assistant.getByRole("button", { name: "Save" }));

  expect(await assistant.findByText("Saved.")).toBeTruthy();
  const body = JSON.parse(String(call(fetch, "POST", "/agents")?.body));
  expect(body).toMatchObject({ name: "Assistant", policy: { business_facts: "Open daily." } });
  expect(body.system_prompt.length).toBeGreaterThan(0);
  expect(assistant.getByText("Switched off")).toBeTruthy();
});

test("trying a question shows the reply and the documents it used, then it is switched on and off", async () => {
  let current = agent();
  const fetch = server({
    "GET /agents": () => reply(200, [current]),
    "POST /agents/a1/test": () => reply(200, { action: "reply", reply_text: "It is 300.", sources: ["prices.pdf"] }),
    "POST /agents/a1/activate": () => {
      current = agent({ status: "active", active_version: 1 });
      return reply(200, current);
    },
    "PATCH /agents/a1": () => {
      current = agent({ status: "inactive", active_version: 1 });
      return reply(200, current);
    },
  });
  render(<App />);
  const user = userEvent.setup();
  const assistant = await section("Assistant");

  await user.type(await assistant.findByLabelText("Try a question"), "How much?");
  await user.click(assistant.getByRole("button", { name: "Ask" }));
  expect(await assistant.findByText("It is 300.")).toBeTruthy();
  expect(assistant.getByText("How much?")).toBeTruthy();
  expect(assistant.getByText("From: prices.pdf")).toBeTruthy();

  const toggle = assistant.getByRole("switch", { name: "Assistant answers customers" });
  expect(toggle.getAttribute("aria-checked")).toBe("false");
  await user.click(toggle);
  expect(await assistant.findByText("Switched on")).toBeTruthy();
  expect(toggle.getAttribute("aria-checked")).toBe("true");
  await user.click(toggle);
  expect(await assistant.findByText("Switched off")).toBeTruthy();
  expect(JSON.parse(String(call(fetch, "PATCH", "/agents/a1")?.body))).toEqual({ status: "inactive" });
});

test("saved changes that are not live yet are pointed out", async () => {
  server({
    "GET /agents": () =>
      reply(200, [agent({ status: "active", active_version: 1, latest: { ...agent().latest, version: 2 } })]),
  });
  render(<App />);
  const assistant = await section("Assistant");

  expect(await assistant.findByRole("button", { name: "Publish changes" })).toBeTruthy();
});

test("an own key is typed hidden, saved, shown by its last letters and removed", async () => {
  let status: object = { own_key: false, last4: null, last_error: null };
  const fetch = server({
    "GET /llm-key": () => reply(200, status),
    "PUT /llm-key": () => {
      status = { own_key: true, last4: "9876", last_error: "quota" };
      return reply(200, status);
    },
    "DELETE /llm-key": () => {
      status = { own_key: false, last4: null, last_error: null };
      return reply(204);
    },
  });
  render(<App />);
  const user = userEvent.setup();
  const key = await section("OpenAI key");
  const field = await key.findByLabelText("Your OpenAI API key");
  expect(field.getAttribute("type")).toBe("password");

  await user.type(field, "sk-own-key-9876");
  await user.click(key.getByRole("button", { name: "Save key" }));

  expect(await key.findByText("Using your own key ending 9876.")).toBeTruthy();
  expect(key.getByRole("alert").textContent).toContain("no credit");
  expect(JSON.parse(String(call(fetch, "PUT", "/llm-key")?.body))).toEqual({ key: "sk-own-key-9876" });
  await user.click(key.getByRole("button", { name: "Remove your key" }));
  expect(await key.findByText("Using the platform's shared key.")).toBeTruthy();
});

test("controls appear only with permission", async () => {
  server({ "GET /documents": () => reply(200, [document_()]), "GET /agents": () => reply(200, [agent()]) }, [
    "tenant.read",
    "knowledge.read",
    "agents.read",
  ]);
  render(<App />);

  expect(await screen.findByText("prices.pdf")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Upload" })).toBeNull();
  expect(screen.queryByRole("button", { name: /Delete/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  expect(screen.queryByRole("region", { name: "OpenAI key" })).toBeNull();
});
