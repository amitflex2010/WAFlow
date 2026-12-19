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

type Routes = Record<string, (body: unknown) => Response>;

function server(routes: Routes = {}, who: object = me()) {
  const all: Routes = {
    "GET /auth/me": () => reply(200, who),
    "GET /platform/tenants": () =>
      reply(200, [{ id: "t1", name: "Corner Shop", status: "active", admin: null, whatsapp: null }]),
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

const owner = (permissions: string[]) =>
  me({
    is_platform_admin: false,
    active_tenant_id: "t1",
    permissions: ["tenant.read", ...permissions],
    memberships: [{ tenant_id: "t1", name: "Corner Shop", role: "owner", status: "active" }],
  });

beforeEach(() => window.history.pushState({}, "", "/admin"));

test("a business sees what could not be answered and can take it off the list", async () => {
  window.history.pushState({}, "", "/");
  let items = [{ question: "Do you have parking?", times: 2, last_asked: "2026-12-20T10:00:00Z" }];
  const fetch = server(
    {
      "GET /tenant": () => reply(200, { id: "t1", name: "Corner Shop", status: "active", timezone: "Asia/Kolkata" }),
      "GET /knowledge/unanswered": () => reply(200, items),
      "POST /knowledge/unanswered/dismiss": () => {
        items = [];
        return reply(204);
      },
    },
    owner(["knowledge.read", "knowledge.manage"]),
  );
  render(<App />);
  const user = userEvent.setup();
  const section = within(await screen.findByRole("region", { name: "Questions it couldn't answer" }));

  expect(await section.findByText("Do you have parking?")).toBeTruthy();
  expect(section.getByText(/asked 2 times/)).toBeTruthy();
  await user.click(section.getByRole("button", { name: "Dismiss" }));

  expect(await section.findByText("Nothing so far.")).toBeTruthy();
  expect(sent(fetch, "POST", "/knowledge/unanswered/dismiss")).toEqual({ question: "Do you have parking?" });
});

const result = {
  id: "r1",
  question: "When do you open?",
  expected: "answer",
  expected_document: null,
  status: "done",
  reply: "We open at 10.",
  action: "reply",
  intent: "faq",
  knowledge: "answered",
  excerpts: [{ filename: "hours.txt", text: "We open at ten." }],
  verdict: "unsupported",
  verdict_reason: "Ten is not stated.",
  override: null,
  error_code: null,
  passed: true,
};

const summary = {
  cases: 1,
  done: 1,
  failed: 0,
  passed: 1,
  claim_answers: 1,
  unsupported: 1,
  unsupported_rate: 1,
  dont_know: 0,
  handoff_precision: null,
  handoff_recall: null,
  decline_accuracy: null,
  retrieval_cases: 0,
  retrieval_hits: 0,
  input_tokens: 400,
  output_tokens: 80,
  average_latency_ms: 900,
};

const run = { id: "run1", status: "done", model: "m", top_k: 5, created_at: "2026-12-20T10:00:00Z" };

async function quality(routes: Routes = {}) {
  const base = "/platform/tenants/t1/evals";
  const fetch = server({
    [`GET ${base}/cases`]: () =>
      reply(200, [{ id: "c1", question: "When do you open?", expected: "answer", expected_document: null }]),
    [`GET ${base}/runs`]: () => reply(200, [run]),
    [`GET ${base}/runs/run1`]: () => reply(200, { ...run, summary, results: [result] }),
    ...routes,
  });
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByText("Answer quality"));
  return { fetch, user };
}

test("the super admin sees the measures and each graded answer", async () => {
  await quality();

  expect(await screen.findByText("Unsupported claims: 100% (1 of 1)")).toBeTruthy();
  expect(screen.getByText("Behaved as expected: 1 of 1")).toBeTruthy();
  expect(screen.getByText("Handoff precision / recall: – / –")).toBeTruthy();
  expect(screen.getByText("We open at 10.")).toBeTruthy();
  expect(screen.getByText(/Ten is not stated/)).toBeTruthy();
  expect(screen.getByText("We open at ten.")).toBeTruthy();
});

test("the super admin adds a question, runs the set and overrules a verdict", async () => {
  const base = "/platform/tenants/t1/evals";
  const { fetch, user } = await quality({
    [`POST ${base}/cases`]: () => reply(201, {}),
    [`POST ${base}/runs`]: () => reply(201, run),
    [`PUT ${base}/runs/run1/results/r1/verdict`]: () => reply(204),
  });

  await user.type(await screen.findByLabelText("Test question"), "Do you have parking?");
  await user.selectOptions(screen.getByLabelText("It should"), "dont_know");
  await user.click(screen.getByRole("button", { name: "Add question" }));
  await screen.findByText("Question added.");
  await user.click(screen.getByRole("button", { name: "Run the set" }));
  await user.selectOptions(await screen.findByLabelText("Your verdict"), "supported");

  expect(sent(fetch, "POST", `${base}/cases`)).toEqual({
    question: "Do you have parking?",
    expected: "dont_know",
    expected_document: null,
  });
  expect(sent(fetch, "PUT", `${base}/runs/run1/results/r1/verdict`)).toEqual({ verdict: "supported" });
});
