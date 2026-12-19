import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status });
}

const ALL = ["tenant.read", "conversations.read", "conversations.assign", "whatsapp.send"];

const me = (permissions: string[]) => ({
  user: { id: "u1", email: "asha@example.com", full_name: "Asha" },
  active_tenant_id: "t1",
  memberships: [{ tenant_id: "t1", name: "Asha Studio", role: "owner", status: "active" }],
  permissions,
  is_platform_admin: false,
  must_change_password: false,
});
const tenant = { id: "t1", name: "Asha Studio", industry: "general", status: "active", timezone: "Asia/Kolkata" };

const conversation = (changes: object = {}) => ({
  id: "c1",
  status: "human_required",
  last_message_at: "2026-12-20T10:00:00Z",
  contact: { id: "k1", phone_e164: "+919800000001", display_name: "Ravi", consent_status: "unknown" },
  assignee: null,
  unread: 2,
  handoff_reason: "complaint",
  last_text: "This is late",
  ...changes,
});

const message = (changes: object = {}) => ({
  id: "m1",
  direction: "inbound",
  source: "customer",
  message_type: "text",
  text_body: "Where is my order?",
  provider_status: null,
  error_code: null,
  created_at: "2026-12-20T10:00:00Z",
  sent_by: null,
  ...changes,
});

const detail = (changes: object = {}) => ({
  ...conversation(),
  messages: [message()],
  total_messages: 1,
  notes: [],
  reply_blocked: null,
  ...changes,
});

type Routes = Record<string, (body: unknown) => Response>;

function server(routes: Routes = {}, permissions = ALL) {
  const all: Routes = {
    "GET /auth/me": () => reply(200, me(permissions)),
    "GET /tenant": () => reply(200, tenant),
    "GET /conversations?": () => reply(200, [conversation()]),
    "GET /conversations/c1?limit=100": () => reply(200, detail()),
    "GET /conversations/staff": () =>
      reply(200, [
        { id: "u1", name: "Asha" },
        { id: "u2", name: "Meera" },
      ]),
    "POST /conversations/c1/read": () => reply(204),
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

async function open() {
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: /Ravi/ }));
  await screen.findByText("Where is my order?");
  return user;
}

beforeEach(() => window.history.pushState({}, "", "/inbox"));

test("the list says who is waiting, and opening a conversation marks it read", async () => {
  const fetch = server();
  render(<App />);
  const row = await screen.findByRole("button", { name: /Ravi/ });

  expect(row.textContent).toContain("Needs a person");
  expect(row.textContent).toContain("2 new");
  await userEvent.setup().click(row);

  expect(await screen.findByText("Where is my order?")).toBeTruthy();
  expect(screen.getByText("Handed over: a complaint")).toBeTruthy();
  await waitFor(() => expect(call(fetch, "POST", "/conversations/c1/read")).toBeTruthy());
});

test("filters and search ask the server", async () => {
  const fetch = server({
    "GET /conversations?status=human_required": () => reply(200, []),
    "GET /conversations?status=human_required&q=ravi": () => reply(200, []),
  });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("button", { name: /Ravi/ });

  await user.selectOptions(screen.getByLabelText("Show"), "needs");
  expect(await screen.findByText("No conversations here.")).toBeTruthy();
  await user.type(screen.getByLabelText("Search by name or number"), "ravi{Enter}");

  await waitFor(() => expect(call(fetch, "GET", "/conversations?status=human_required&q=ravi")).toBeTruthy());
});

test("a reply is sent and appears in the thread with its sender", async () => {
  let thread = [message()];
  const fetch = server({
    "GET /conversations/c1?limit=100": () => reply(200, detail({ messages: thread })),
    "POST /conversations/c1/reply": () => {
      thread = [
        ...thread,
        message({ id: "m2", direction: "outbound", source: "human", sent_by: "Asha", text_body: "On its way" }),
      ];
      return reply(200, conversation({ status: "human_active" }));
    },
  });
  const user = await open();

  await user.type(screen.getByLabelText("Your reply"), "On its way");
  await user.click(screen.getByRole("button", { name: "Send" }));

  expect(await screen.findByText("On its way", { selector: "p" })).toBeTruthy();
  expect(JSON.parse(String(call(fetch, "POST", "/conversations/c1/reply")?.body))).toEqual({ text: "On its way" });
  expect((screen.getByLabelText("Your reply") as HTMLTextAreaElement).value).toBe("");
});

test("a refused reply keeps what was typed and says why", async () => {
  server({ "POST /conversations/c1/reply": () => reply(409, { message: "Meera is handling this conversation." }) });
  const user = await open();

  await user.type(screen.getByLabelText("Your reply"), "Hello");
  await user.click(screen.getByRole("button", { name: "Send" }));

  expect(await screen.findByText("Meera is handling this conversation.")).toBeTruthy();
  expect((screen.getByLabelText("Your reply") as HTMLTextAreaElement).value).toBe("Hello");
});

test("outside the window there is no reply box, only the reason", async () => {
  server({ "GET /conversations/c1?limit=100": () => reply(200, detail({ reply_blocked: "window_closed" })) });
  await open();

  expect(screen.getByText(/within 24 hours/)).toBeTruthy();
  expect(screen.queryByLabelText("Your reply")).toBeNull();
});

test("a message that was not sent says so", async () => {
  server({
    "GET /conversations/c1?limit=100": () =>
      reply(
        200,
        detail({
          messages: [
            message(),
            message({ id: "m2", direction: "outbound", source: "ai", provider_status: "failed", error_code: "131026" }),
          ],
        }),
      ),
  });
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole("button", { name: /Ravi/ }));

  expect(await screen.findByText("Not sent (131026)")).toBeTruthy();
  expect(screen.getByText(/^Assistant/)).toBeTruthy();
});

test("hand back, take over and resolve follow the state", async () => {
  let current = detail();
  const set = (changes: object) => {
    current = detail(changes);
    return reply(200, current);
  };
  const fetch = server({
    "GET /conversations/c1?limit=100": () => reply(200, current),
    "POST /conversations/c1/resume-ai": () => set({ status: "open", handoff_reason: null }),
    "POST /conversations/c1/handoff": () => set({ handoff_reason: "staff" }),
    "POST /conversations/c1/resolve": () => set({ status: "resolved", reply_blocked: "conversation_closed" }),
  });
  const user = await open();

  await user.click(screen.getByRole("button", { name: "Hand back to assistant" }));
  await user.click(await screen.findByRole("button", { name: "Take over" }));
  await user.click(await screen.findByRole("button", { name: "Resolve" }));

  expect(await screen.findByText("This conversation is finished.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Resolve" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Take over" })).toBeNull();
  expect(call(fetch, "POST", "/conversations/c1/resolve")).toBeTruthy();
});

test("a manager assigns it to anyone on the team", async () => {
  const fetch = server({ "POST /conversations/c1/assign": () => reply(200, conversation()) });
  const user = await open();

  await user.selectOptions(await screen.findByLabelText("Assigned to"), "u2");

  await waitFor(() => expect(call(fetch, "POST", "/conversations/c1/assign")).toBeTruthy());
  expect(JSON.parse(String(call(fetch, "POST", "/conversations/c1/assign")?.body))).toEqual({ user_id: "u2" });
});

test("others can only take it or release it, and cannot take someone else's", async () => {
  const fetch = server({ "POST /conversations/c1/assign": () => reply(200, conversation()) }, [
    "tenant.read",
    "conversations.read",
    "whatsapp.send",
  ]);
  const user = await open();
  expect(screen.queryByLabelText("Assigned to")).toBeNull();

  await user.click(screen.getByRole("button", { name: "Assign to me" }));

  await waitFor(() => expect(call(fetch, "POST", "/conversations/c1/assign")).toBeTruthy());
  expect(JSON.parse(String(call(fetch, "POST", "/conversations/c1/assign")?.body))).toEqual({ user_id: "u1" });
});

test("someone else's conversation shows who has it and offers no actions to an agent", async () => {
  server({ "GET /conversations/c1?limit=100": () => reply(200, detail({ assignee: { id: "u2", name: "Meera" } })) }, [
    "tenant.read",
    "conversations.read",
    "whatsapp.send",
  ]);
  await open();

  expect(screen.getByText("Meera is handling this conversation.")).toBeTruthy();
  expect(screen.queryByLabelText("Your reply")).toBeNull();
  expect(screen.queryByRole("button", { name: "Resolve" })).toBeNull();
});

test("a note is added and listed apart from the messages", async () => {
  let notes: object[] = [];
  const fetch = server({
    "GET /conversations/c1?limit=100": () => reply(200, detail({ notes })),
    "POST /conversations/c1/notes": () => {
      notes = [{ id: "n1", body: "Call first", author: "Asha", created_at: "2026-12-20T10:05:00Z" }];
      return reply(201);
    },
  });
  const user = await open();

  await user.type(screen.getByLabelText("Note for your team"), "Call first");
  await user.click(screen.getByRole("button", { name: "Add note" }));

  const region = within(screen.getByRole("region", { name: "Notes" }));
  expect(await region.findByText("Call first", { selector: "p" })).toBeTruthy();
  expect(JSON.parse(String(call(fetch, "POST", "/conversations/c1/notes")?.body))).toEqual({ body: "Call first" });
});
