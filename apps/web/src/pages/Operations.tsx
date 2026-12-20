import { useCallback, useEffect, useState } from "react";
import { api, type FailedJob, type Health, type TenantUsage } from "../services/api";
import { rupees } from "./Billing";
import { Mark } from "./Shell";

const KINDS: Record<FailedJob["kind"], string> = {
  webhook: "Receiving from WhatsApp",
  message: "Sending a message",
  assistant: "The assistant answering",
  document: "Reading a document",
};

/** Load on arrival, when the question changes, and on request. */
function useLoaded<T>(fetcher: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState("");
  const [round, setRound] = useState(0);

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new round means load again
  useEffect(() => {
    let live = true;
    setData(null);
    fetcher().then(
      (found) => {
        if (!live) return;
        setData(found);
        setProblem("");
      },
      (error: Error) => live && setProblem(error.message),
    );
    return () => {
      live = false;
    };
  }, [fetcher, round]);

  const status = (
    <>
      {problem && <p role="alert">{problem}</p>}
      {!data && !problem && <p>Loading…</p>}
      <button type="button" onClick={() => setRound((n) => n + 1)}>
        Refresh
      </button>
    </>
  );
  return { data, status };
}

const count = (n: number) => n.toLocaleString("en-US");

function Business({ tenant, currency }: { tenant: TenantUsage; currency: string }) {
  return (
    <li className="tenant">
      <div className="who">
        <Mark id={tenant.id} name={tenant.name} />
        <h3>{tenant.name}</h3>
      </div>
      <p>
        {tenant.status} · {tenant.whatsapp_status ? `WhatsApp ${tenant.whatsapp_status}` : "WhatsApp not connected"}
      </p>
      <p>
        {count(tenant.messages_in)} received, {count(tenant.messages_out)} sent, {count(tenant.ai_replies)} by the
        assistant
      </p>
      <p>
        {count(tenant.handoffs)} handed over, {count(tenant.chats_waiting)} waiting now
      </p>
      <p>
        {count(tenant.documents_ready)} ready, {count(tenant.documents_failed)} failed
      </p>
      <p>
        {count(tenant.tokens_shared)} on the shared key, {count(tenant.tokens_own)} on their own
      </p>
      <p>{count(tenant.failures)} failures</p>
      {tenant.estimated_cost !== null && (
        <p>
          Model cost about {tenant.estimated_cost.toFixed(2)} {currency} on the shared key
        </p>
      )}
      <p>
        {count(tenant.unanswered)} questions not answered, {count(tenant.eval_tokens)} tokens spent on test runs
      </p>
      <p>
        {tenant.plan
          ? `${tenant.plan}: ${count(tenant.plan_used)} of ${tenant.plan_limit === null ? "unlimited" : count(tenant.plan_limit)} AI conversations`
          : "No plan"}
      </p>
    </li>
  );
}

export function Overview() {
  const [days, setDays] = useState(30);
  const fetcher = useCallback(() => api.platformUsage(days), [days]);
  const { data, status } = useLoaded(fetcher);
  return (
    <section aria-label="Overview">
      <h2>Overview</h2>
      <label>
        Period
        <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
          <option value={1}>Last 24 hours</option>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
        </select>
      </label>
      {status}
      <p>Model use is counted in tokens. Messages, the assistant and documents are listed per business.</p>
      {data && <p>Received in this period: {rupees(data.received_minor_units)}</p>}
      {data?.tenants.length === 0 && <p>No businesses yet.</p>}
      <ul className="cards">
        {data?.tenants.map((tenant) => (
          <Business key={tenant.id} tenant={tenant} currency={data.cost_currency} />
        ))}
      </ul>
    </section>
  );
}

export function FailedJobs() {
  const { data, status } = useLoaded(api.failedJobs);
  return (
    <section aria-label="Failed jobs">
      <h2>Failed jobs</h2>
      {status}
      {data?.length === 0 && <p>Nothing has failed in the last 30 days.</p>}
      <ul>
        {data?.map((job) => (
          <li key={`${job.kind}-${job.id}`}>
            <Mark id={job.tenant_id} name={job.tenant_name} small /> <strong>{job.tenant_name}</strong>{" "}
            <span>{KINDS[job.kind]}</span> <code>{job.code}</code> <small>{new Date(job.at).toLocaleString()}</small>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Counts({ title, counts }: { title: string; counts: Record<string, number> }) {
  const found = Object.entries(counts);
  return (
    <div>
      <h3>{title}</h3>
      {found.length === 0 ? (
        <p>None.</p>
      ) : (
        <ul>
          {found.map(([name, total]) => (
            <li key={name}>
              {name}: {total}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const WAITING: Record<string, string> = {
  events: "Events from WhatsApp",
  outbound: "Outgoing messages",
  runs: "Assistant answers",
};

function Oldest({ seconds }: { seconds: Record<string, number> }) {
  const found = Object.entries(seconds).filter(([, age]) => age >= 60);
  return (
    <div>
      <h3>Longest wait</h3>
      {found.length === 0 ? (
        <p>Nothing has waited more than a minute.</p>
      ) : (
        <ul>
          {found.map(([name, age]) => (
            <li key={name}>
              {WAITING[name] ?? name}: {Math.floor(age / 60)} minutes
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const up = (ok: boolean) => (ok ? "up" : "down");

export function SystemHealth() {
  const { data, status } = useLoaded<Health>(api.platformHealth);
  return (
    <section aria-label="Health">
      <h2>Health</h2>
      {status}
      {data && (
        <>
          <p>Database: {up(data.database)}</p>
          <p>Queue: {up(data.queue_broker)}</p>
          <p>Workers: {data.workers > 0 ? `${data.workers} answering` : "none answering"}</p>
          <div className="tiles">
            <Counts title="Jobs waiting" counts={data.queues} />
            <Counts title="Events from WhatsApp" counts={data.events} />
            <Counts title="Outgoing messages" counts={data.outbound} />
            <Counts title="Assistant answers" counts={data.runs} />
            <Oldest seconds={data.oldest_seconds} />
          </div>
        </>
      )}
    </section>
  );
}
