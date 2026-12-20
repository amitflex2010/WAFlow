/** What needs the operator, from figures the platform already has, and each business's painted mark. */

import type { TenantDetail, TenantUsage } from "./api";

export type Level = "Act now" | "Check today" | "Watch" | "All clear" | "Suspended" | "Not checked";

const RANK: Record<Level, number> = {
  "Act now": 5,
  "Check today": 4,
  Watch: 3,
  "Not checked": 2,
  "All clear": 1,
  Suspended: 0,
};
const PLAN_NEARLY = 0.8;

const found = (level: Level, reason: string) => ({ level, reason, rank: RANK[level] });
const many = (n: number, one: string, more: string) => `${n} ${n === 1 ? one : more}`;

export function attention(tenant: TenantDetail, usage: TenantUsage | null) {
  if (tenant.status === "suspended") return found("Suspended", "Nothing is sent or changed.");
  if (tenant.whatsapp?.connection_status === "token_invalid")
    return found("Act now", "Meta rejected the access token, so customers get no reply.");
  if (!usage) return found("Not checked", "Use figures could not be loaded.");
  if (usage.chats_waiting)
    return found("Check today", `${many(usage.chats_waiting, "chat is", "chats are")} waiting for a person.`);
  if (usage.failures)
    return found("Check today", `${many(usage.failures, "failure", "failures")} in the last 24 hours.`);
  if (usage.documents_failed)
    return found("Check today", `${many(usage.documents_failed, "document", "documents")} could not be read.`);
  if (!tenant.whatsapp) return found("Watch", "WhatsApp is not connected yet.");
  if (usage.plan_limit && usage.plan_used >= usage.plan_limit * PLAN_NEARLY) {
    const percent = Math.floor((usage.plan_used / usage.plan_limit) * 100);
    return found("Watch", `${percent}% of the plan's AI conversations are used.`);
  }
  return found("All clear", "Nothing needs you.");
}

// Chosen to hold white text, and kept apart from the red that marks a problem.
const COLOURS = ["#2364aa", "#8a3f97", "#8a5a10", "#1f7a6d", "#a63d6b", "#4a5899"];

/** The colour follows the business's id, so renaming it does not repaint it. */
export function mark(id: string, name: string) {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? words[0][0] + words[1][0] : (words[0]?.slice(0, 2) ?? "?");
  const sum = [...id].reduce((total, c) => total + c.charCodeAt(0), 0);
  return { letters: letters.toUpperCase(), colour: COLOURS[sum % COLOURS.length] };
}
