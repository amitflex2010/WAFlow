import { useCallback, useEffect, useState } from "react";
import { type Agent, api, type TryResult } from "../services/api";
import { Field, Form } from "./Form";
import { Icon } from "./Icon";

const DEFAULT_INSTRUCTIONS = "Answer politely and briefly, in the customer's language.";

export function Assistant({ canManage }: { canManage: boolean }) {
  const [agent, setAgent] = useState<Agent | null | undefined>(undefined);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState("");
  const [answer, setAnswer] = useState<TryResult | null>(null);
  const [asked, setAsked] = useState("");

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
      <div className="section-head">
        <h2>Assistant</h2>
        {agent !== undefined && (
          <div className="power">
            {canManage && agent && unpublished && (
              <button type="button" onClick={() => run(() => api.activateAgent(agent.id))}>
                <Icon name="upload" />
                Publish changes
              </button>
            )}
            <strong>{on ? "Switched on" : "Switched off"}</strong>
            {canManage && agent && (
              <button
                type="button"
                role="switch"
                className="toggle"
                aria-checked={on}
                aria-label="Assistant answers customers"
                onClick={() =>
                  run(() => (on ? api.updateAgent(agent.id, { status: "inactive" }) : api.activateAgent(agent.id)))
                }
              />
            )}
          </div>
        )}
      </div>
      {problem && <p role="alert">{problem}</p>}
      {agent !== undefined && (
        <div className="split">
          <div className="box">
            <h3>
              <Icon name="gear" /> Instructions
            </h3>
            {canManage ? (
              <Form
                key={agent?.id ?? "new"}
                submit="Save"
                icon="check"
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
                    rows={5}
                    maxLength={8000}
                    required
                    defaultValue={agent?.latest.system_prompt ?? DEFAULT_INSTRUCTIONS}
                  />
                </label>
                <label>
                  Extra facts
                  <textarea
                    name="business_facts"
                    rows={5}
                    maxLength={8000}
                    placeholder="Opening hours, address, anything not in your documents"
                    defaultValue={agent?.latest.policy.business_facts ?? ""}
                  />
                </label>
              </Form>
            ) : (
              agent && <p>{agent.latest.system_prompt}</p>
            )}
            {saved && <p role="status">Saved.</p>}
          </div>
          {canManage && agent && (
            <div className="box trial">
              <h3>
                <Icon name="chat" /> Try it
              </h3>
              <div className="chat">
                {!asked && <p className="quiet">Ask something a customer might ask, and see the reply here.</p>}
                {asked && <p className="bubble">{asked}</p>}
                {asked && !answer && <p className="quiet">Waiting for the reply…</p>}
                {answer && (
                  <div className="bubble reply" role="status">
                    <p>{answer.reply_text ?? "No reply."}</p>
                    {answer.action === "handoff" && <p>This would go to a person.</p>}
                    {answer.sources.length > 0 && <small>From: {answer.sources.join(", ")}</small>}
                  </div>
                )}
              </div>
              <Form
                submit="Ask"
                icon="send"
                resetOnDone
                action={async (values) => {
                  setAnswer(null);
                  setAsked(values.message);
                  try {
                    setAnswer(await api.tryAgent(agent.id, values.message));
                  } catch (error) {
                    setAsked("");
                    throw error;
                  }
                }}
              >
                <Field label="Try a question" name="message" maxLength={2000} autoComplete="off" />
              </Form>
              <p className="quiet">Nothing is sent on WhatsApp. Each try uses the model and costs a little.</p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
