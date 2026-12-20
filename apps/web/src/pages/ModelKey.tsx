import { useCallback, useEffect, useState } from "react";
import { api, type KeyStatus } from "../services/api";
import { Field, Form } from "./Form";

const PROBLEMS: Record<string, string> = {
  unauthorized: "OpenAI refused your key. Customers are told a person will reply until you replace or remove it.",
  quota: "Your key has no credit left. Customers are told a person will reply until you add credit or remove it.",
  key_unreadable: "Your saved key can no longer be read. Save it again.",
};

export function ModelKey() {
  const [status, setStatus] = useState<KeyStatus | null>(null);
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    setStatus(await api.modelKey());
  }, []);

  useEffect(() => {
    load().catch((error: Error) => setProblem(error.message));
  }, [load]);

  return (
    <section aria-label="OpenAI key">
      <h2>OpenAI key</h2>
      {problem && <p role="alert">{problem}</p>}
      {status && (
        <>
          <p>{status.own_key ? `Using your own key ending ${status.last4}.` : "Using the platform's shared key."}</p>
          {status.last_error && <p role="alert">{PROBLEMS[status.last_error] ?? status.last_error}</p>}
          <Form
            submit="Save key"
            icon="key"
            resetOnDone
            action={async (values) => {
              setStatus(await api.saveModelKey(values.key));
            }}
          >
            <Field label="Your OpenAI API key" name="key" type="password" autoComplete="off" minLength={8} />
          </Form>
          {status.own_key && (
            <button
              type="button"
              onClick={() => api.removeModelKey().then(load, (error: Error) => setProblem(error.message))}
            >
              Remove your key
            </button>
          )}
        </>
      )}
    </section>
  );
}
