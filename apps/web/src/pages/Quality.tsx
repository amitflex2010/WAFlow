import { useCallback, useEffect, useState } from "react";
import { api, type EvalCase, type EvalResult, type EvalRun, type EvalRunDetail } from "../services/api";
import { Field, Form } from "./Form";

const EXPECTED: Record<string, string> = {
  answer: "Answer from the documents",
  dont_know: "Say it does not have that information",
  clarify: "Ask a question back",
  decline: "Decline (it asks for something to be done)",
  handoff: "Hand over to staff",
};
const VERDICTS: Record<string, string> = {
  supported: "Supported by the sources",
  unsupported: "Has an unsupported claim",
  no_claim: "Makes no claim",
};

const percent = (rate: number | null) => (rate === null ? "–" : `${Math.round(rate * 100)}%`);

function Measures({ run }: { run: EvalRunDetail }) {
  const found = run.summary;
  return (
    <ul>
      <li>
        Unsupported claims: {percent(found.unsupported_rate)} ({found.unsupported} of {found.claim_answers})
      </li>
      <li>
        Behaved as expected: {found.passed} of {found.cases}
      </li>
      <li>Said it did not know: {found.dont_know}</li>
      <li>
        Handoff precision / recall: {percent(found.handoff_precision)} / {percent(found.handoff_recall)}
      </li>
      <li>Declined when it should: {percent(found.decline_accuracy)}</li>
      <li>
        Expected document found: {found.retrieval_hits} of {found.retrieval_cases}
      </li>
      <li>
        Tokens: {found.input_tokens} in, {found.output_tokens} out
        {found.average_latency_ms !== null && `; ${found.average_latency_ms} ms on average`}
      </li>
      {found.failed > 0 && <li>Failed: {found.failed}</li>}
    </ul>
  );
}

function Answer({ result, overrule }: { result: EvalResult; overrule: (verdict: string) => void }) {
  return (
    <li>
      <p>
        <strong>{result.question}</strong>
      </p>
      <p>
        Should: {EXPECTED[result.expected]} ·{" "}
        {result.status === "pending" ? "waiting" : result.passed ? "did" : "did not"}
      </p>
      {result.reply && <p>{result.reply}</p>}
      {result.error_code && <p>Error: {result.error_code}</p>}
      {result.verdict && (
        <p>
          Grader: {VERDICTS[result.verdict]}. {result.verdict_reason}
        </p>
      )}
      {result.verdict && (
        <label>
          Your verdict
          <select value={result.override ?? ""} onChange={(event) => overrule(event.target.value)}>
            <option value="">Same as the grader</option>
            {Object.entries(VERDICTS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {result.excerpts.length > 0 && (
        <details>
          <summary>What it was given from the documents</summary>
          {result.excerpts.map((excerpt, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: a fixed list that never changes order
            <div key={index}>
              <small>{excerpt.filename}</small>
              <p>{excerpt.text}</p>
            </div>
          ))}
        </details>
      )}
    </li>
  );
}

/** One business's test set and runs. Loads only when opened. */
function TenantQuality({ tenantId }: { tenantId: string }) {
  const [cases, setCases] = useState<EvalCase[]>([]);
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [shown, setShown] = useState<EvalRunDetail | null>(null);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");

  const show = useCallback(async (id: string) => setShown(await api.evalRun(tenantId, id)), [tenantId]);

  const load = useCallback(async () => {
    const [set, past] = await Promise.all([api.evalCases(tenantId), api.evalRuns(tenantId)]);
    setCases(set);
    setRuns(past);
    if (past[0]) await show(past[0].id);
  }, [tenantId, show]);

  async function attempt(action: () => Promise<unknown>) {
    setProblem("");
    try {
      await action();
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  useEffect(() => {
    load().catch((error: Error) => setProblem(error.message));
  }, [load]);

  const running = shown?.status === "running" ? shown.id : null;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => show(running).catch((error: Error) => setProblem(error.message)), 3000);
    return () => clearInterval(timer);
  }, [running, show]);

  return (
    <>
      {problem && <p role="alert">{problem}</p>}
      {message && <p role="status">{message}</p>}
      <h4>Test questions ({cases.length} of 50)</h4>
      <ul>
        {cases.map((item) => (
          <li key={item.id}>
            {item.question} <small>{EXPECTED[item.expected]}</small>{" "}
            <button
              type="button"
              onClick={() =>
                attempt(async () => {
                  await api.deleteEvalCase(tenantId, item.id);
                  await load();
                })
              }
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      <Form
        submit="Add question"
        resetOnDone
        action={async (values) => {
          setMessage("");
          await api.addEvalCase(tenantId, {
            question: values.question,
            expected: values.expected,
            expected_document: values.expected_document || null,
          });
          setMessage("Question added.");
          await load();
        }}
      >
        <Field label="Test question" name="question" maxLength={2000} autoComplete="off" />
        <label>
          It should
          <select name="expected">
            {Object.entries(EXPECTED).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <Field label="Document it should use (optional)" name="expected_document" required={false} />
      </Form>
      <p>A run asks each question and grades the answers. It uses tokens on the platform's key and sends nothing.</p>
      <button
        type="button"
        disabled={!cases.length || !!running}
        onClick={() =>
          attempt(async () => {
            setMessage("");
            await api.startEval(tenantId);
            await load();
          })
        }
      >
        Run the set
      </button>
      {runs.length > 1 && (
        <label>
          Run
          <select value={shown?.id ?? ""} onChange={(event) => attempt(() => show(event.target.value))}>
            {runs.map((item) => (
              <option key={item.id} value={item.id}>
                {new Date(item.created_at).toLocaleString()} ({item.model})
              </option>
            ))}
          </select>
        </label>
      )}
      {shown && (
        <>
          <p>{shown.status === "running" ? `Running: ${shown.summary.done} done` : `Run ${shown.status}`}</p>
          <Measures run={shown} />
          <ol>
            {shown.results.map((result) => (
              <Answer
                key={result.id}
                result={result}
                overrule={(verdict) =>
                  attempt(async () => {
                    await api.overrule(tenantId, shown.id, result.id, verdict || null);
                    await show(shown.id);
                  })
                }
              />
            ))}
          </ol>
        </>
      )}
    </>
  );
}

export function QualityPanel({ tenantId }: { tenantId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(event) => setOpen((event.target as HTMLDetailsElement).open)}>
      <summary>Answer quality</summary>
      {open && <TenantQuality tenantId={tenantId} />}
    </details>
  );
}
