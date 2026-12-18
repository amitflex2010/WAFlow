import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { App } from "./App";

function answer(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));
}

test("says the API is ready when every check passes", async () => {
  answer(200, { database: true, redis: true });

  render(<App />);

  expect(await screen.findByText("API ready")).toBeTruthy();
});

test("names the check that failed", async () => {
  answer(503, { database: false, redis: true });

  render(<App />);

  expect(await screen.findByText("API not ready: database")).toBeTruthy();
});

test("says the API is unreachable when the request fails", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));

  render(<App />);

  expect(await screen.findByText("API unreachable")).toBeTruthy();
});

test("says the API is unreachable when the proxy answers with an error page", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad Gateway", { status: 502 })));

  render(<App />);

  expect(await screen.findByText("API unreachable")).toBeTruthy();
});
