import { useCallback, useEffect, useState } from "react";
import { type Agent, api, type TryResult } from "../services/api";
import { Field, Form } from "./Form";

const DEFAULT_INSTRUCTIONS = "Answer politely and briefly, in the customer's language.";

export function Assistant({ canManage }: { canManage: boolean }) {
  const [agent, setAgent] = useState<Agent | null | undefined>(undefined);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState("");
  const [answer, setAnswer] = useState<TryResult | null>(null);

  // One assistant per business: the live one, else the first.
  const load = useCallback(async () => {
    const agents = await api.agents();
    setAgent(agents.find((a) => a.status === "active") ?? agents[0] ?? null);
  }, []);

  useEffect(() => {
    load().catch((error: Error) => setProblem(error.message));
  }, [load]);

  async function run(action: () => Promise<unknown>) {
    setProblem("");
    try {
      await action();
      await load();
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  const on = agent?.status === "active";
  const unpublished = on && agent.active_version !== agent.latest.version;

  return (
    <section aria-label="Assistant">
      <h2>Assistant</h2>
      {problem && <p role="alert">{problem}</p>}
      {agent !== undefined && (
        <>
          <p>{on ? "Switched on" : "Switched off"}</p>
          {canManage && agent && (
            <p>
              {(!on || unpublished) && (
                <button type="button" onClick={() => run(() => api.activateAgent(agent.id))}>
                  {unpublished ? "Publish changes" : "Switch on"}
                </button>
              )}
              {on && (
                <button type="button" onClick={() => run(() => api.updateAgent(agent.id, { status: "inactive" }))}>
                  Switch off
                </button>
              )}
            </p>
          )}
          {canManage ? (
            <Form
              key={agent?.id ?? "new"}
              submit="Save"
              action={async (values) => {
                setSaved(false);
                const changes = {
                  system_prompt: values.system_prompt,
                  policy: { business_facts: values.business_facts },
                };
                if (agent) await api.updateAgent(agent.id, changes);
                else await api.createAgent({ name: "Assistant", ...changes });
                setSaved(true);
                await load();
              }}
            >
              <label>
                How it should behave
                <textarea
                  name="system_prompt"
                  rows={3}
                  maxLength={8000}
                  required
                  defaultValue={agent?.latest.system_prompt ?? DEFAULT_INSTRUCTIONS}
                />
              </label>
              <label>
                Extra facts
                <textarea
                  name="business_facts"
                  rows={3}
                  maxLength={8000}
                  defaultValue={agent?.latest.policy.business_facts ?? ""}
                />
              </label>
            </Form>
          ) : (
            agent && <p>{agent.latest.system_prompt}</p>
          )}
          {saved && <p role="status">Saved.</p>}
          {canManage && agent && (
            <>
              <Form
                submit="Ask"
                action={async (values) => {
                  setAnswer(null);
                  setAnswer(await api.tryAgent(agent.id, values.message));
                }}
              >
                <Field label="Try a question" name="message" maxLength={2000} autoComplete="off" />
              </Form>
              <p>Nothing is sent on WhatsApp. Each try uses the model and costs a little.</p>
              {answer && (
                <div role="status">
                  <p>{answer.reply_text ?? "No reply."}</p>
                  {answer.action === "handoff" && <p>This would go to a person.</p>}
                  {answer.sources.length > 0 && <p>From: {answer.sources.join(", ")}</p>}
                </div>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
