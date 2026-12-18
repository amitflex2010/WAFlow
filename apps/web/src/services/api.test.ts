import { expect, test, vi } from "vitest";
import { ApiError, api } from "./api";

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status });
}

function server(handler: (url: string) => Response) {
  const mock = vi.fn(async (url: string, _init?: RequestInit) => handler(url));
  vi.stubGlobal("fetch", mock);
  return mock;
}

const calls = (mock: ReturnType<typeof server>, path: string) => mock.mock.calls.filter(([url]) => url === path).length;

test("two requests that expire together refresh the sign-in only once", async () => {
  let refreshed = false;
  const fetch = server((url) => {
    if (url === "/api/v1/auth/refresh") {
      refreshed = true;
      return reply(204);
    }
    return refreshed ? reply(200, []) : reply(401, { code: "unauthenticated", message: "Sign in." });
  });

  await Promise.all([api.members(), api.invitations()]);

  expect(calls(fetch, "/api/v1/auth/refresh")).toBe(1);
});

test("a refresh that another tab already made is followed by a retry", async () => {
  let tries = 0;
  server((url) => {
    if (url === "/api/v1/auth/refresh") return reply(401, { code: "refresh_raced", message: "Try again." });
    tries += 1;
    return tries === 1 ? reply(401, { code: "unauthenticated", message: "Sign in." }) : reply(200, []);
  });

  await expect(api.members()).resolves.toEqual([]);
});

test("a refused refresh leaves the person signed out", async () => {
  server(() => reply(401, { code: "unauthenticated", message: "Sign in to continue." }));

  await expect(api.me()).rejects.toMatchObject({ status: 401 });
});

test("a server fault during refresh is not reported as signed out", async () => {
  server((url) => (url === "/api/v1/auth/refresh" ? reply(502) : reply(401, { code: "unauthenticated" })));

  await expect(api.me()).rejects.toMatchObject({ status: 502 });
});

test("a wrong password does not try to refresh, and shows the server's message", async () => {
  const fetch = server(() => reply(401, { code: "invalid_credentials", message: "Email or password is incorrect." }));

  await expect(api.login("a@x.com", "nope")).rejects.toEqual(new ApiError(401, "Email or password is incorrect."));
  expect(calls(fetch, "/api/v1/auth/refresh")).toBe(0);
});

test("invalid input names the field", async () => {
  server(() =>
    reply(422, {
      code: "validation_error",
      message: "Some of the input is not valid.",
      details: [{ field: "password", message: "String should have at least 10 characters" }],
    }),
  );

  await expect(api.login("a@x.com", "x")).rejects.toThrow("password: String should have at least 10 characters");
});
