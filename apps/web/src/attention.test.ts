import { expect, test } from "vitest";
import type { TenantDetail, TenantUsage } from "./services/api";
import { attention, mark } from "./services/attention";

const tenant = (changes: Partial<TenantDetail> = {}): TenantDetail => ({
  id: "t1",
  name: "Corner Shop",
  status: "active",
  admin: { full_name: "Owner", email: "owner@shop.example", must_change_password: false },
  whatsapp: { display_phone_number: "+1 555 0100", connection_status: "connected" },
  ...changes,
});

const usage = (changes: Partial<TenantUsage> = {}) =>
  ({
    chats_waiting: 0,
    failures: 0,
    documents_failed: 0,
    plan: null,
    plan_used: 0,
    plan_limit: null,
    ...changes,
  }) as TenantUsage;

const badToken = { display_phone_number: "+1", connection_status: "token_invalid" };

test.each([
  [tenant(), usage(), "All clear", "Nothing needs you."],
  [
    tenant({ whatsapp: badToken }),
    usage({ chats_waiting: 3 }),
    "Act now",
    "Meta rejected the access token, so customers get no reply.",
  ],
  [tenant(), usage({ chats_waiting: 2 }), "Check today", "2 chats are waiting for a person."],
  [tenant(), usage({ chats_waiting: 1 }), "Check today", "1 chat is waiting for a person."],
  [tenant(), usage({ failures: 1 }), "Check today", "1 failure in the last 24 hours."],
  [tenant(), usage({ documents_failed: 2 }), "Check today", "2 documents could not be read."],
  [tenant({ whatsapp: null }), usage(), "Watch", "WhatsApp is not connected yet."],
  [
    tenant(),
    usage({ plan: "Starter", plan_used: 400, plan_limit: 500 }),
    "Watch",
    "80% of the plan's AI conversations are used.",
  ],
  [tenant({ status: "suspended" }), usage({ failures: 9 }), "Suspended", "Nothing is sent or changed."],
  [tenant(), null, "Not checked", "Use figures could not be loaded."],
  [tenant({ whatsapp: badToken }), null, "Act now", "Meta rejected the access token, so customers get no reply."],
])("a business is ranked by what needs the operator (%#)", (business, figures, level, reason) => {
  expect(attention(business, figures)).toMatchObject({ level, reason });
});

test("the worst comes first", () => {
  const rank = (changes: Partial<TenantUsage>) => attention(tenant(), usage(changes)).rank;
  expect(rank({ failures: 1 })).toBeGreaterThan(rank({}));
});

test("a mark is two letters of the name and its colour stays the same", () => {
  expect(mark("t1", "Corner Shop").letters).toBe("CS");
  expect(mark("t1", "Bakery").letters).toBe("BA");
  expect(mark("t1", "  ").letters).toBe("?");
  expect(mark("t1", "Corner Shop").colour).toBe(mark("t1", "Renamed").colour);
});
