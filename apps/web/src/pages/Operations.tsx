import { useCallback, useEffect, useState } from "react";
import { api, type FailedJob, type Health, type TenantUsage } from "../services/api";
import { rupees } from "./Billing";
import { BusinessStatus, Icon, type IconName, WhatsAppStatus } from "./Icon";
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
        <Icon name="retry" />
        Refresh
      </button>
    </>
  );
  return { data, status };
}

const count = (n: number) => n.toLocaleString("en-US");

function Figures({ rows }: { rows: [string, number][] }) {
  return (
    <dl className="rows">
      {rows.map(([name, total]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{count(total)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Business({ tenant, currency }: { tenant: TenantUsage; currency: string }) {
  return (
    <li className="tenant">
      <div className="who">
        <Mark id={tenant.id} name={tenant.name} />
        <div>
          <h3>{tenant.name}</h3>
          <p className="line">
            <BusinessStatus status={tenant.status} />
            <span aria-hidden="true">Business</span>
            <WhatsAppStatus status={tenant.whatsapp_status} />
            <span aria-hidden="true">WhatsApp</span>
          </p>
        </div>
      </div>
      <dl className="figures">
        {(
          [
            ["Received", tenant.messages_in],
            ["Sent", tenant.messages_out],
            ["By the assistant", tenant.ai_replies],
          ] as const
        ).map(([name, total]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{count(total)}</dd>
          </div>
        ))}
      </dl>
      <Figures
        rows={[
          ["Handed over", tenant.handoffs],
          ["Waiting now", tenant.chats_waiting],
          ["Documents ready", tenant.documents_ready],
          ["Documents failed", tenant.documents_failed],
          ["Questions not answered", tenant.unanswered],
          ["Failures", tenant.failures],
        ]}
      />
      <p className="quiet">
        {tenant.plan
          ? `${tenant.plan}: ${count(tenant.plan_used)} of ${tenant.plan_limit === null ? "unlimited" : count(tenant.plan_limit)} AI conversations`
          : "No plan"}
      </p>
      <details>
        <summary>
          <Icon name="bot" /> Model use and cost
        </summary>
        <Figures
          rows={[
            ["Tokens on the shared key", tenant.tokens_shared],
            ["Tokens on their own key", tenant.tokens_own],
            ["Tokens on test runs", tenant.eval_tokens],
          ]}
        />
        {tenant.estimated_cost !== null && (
          <p>
            Model cost about {tenant.estimated_cost.toFixed(2)} {currency} on the shared key
          </p>
        )}
      </details>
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
      <div className="toolbar">
        <label>
          Period
          <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
            <option value={1}>Last 24 hours</option>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
          </select>
        </label>
        {data && <p className="total">Received in this period: {rupees(data.received_minor_units)}</p>}
        {status}
      </div>
      <p className="quiet">
        Model use is counted in tokens. Messages, the assistant and documents are listed per business.
      </p>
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
      {!!data?.length && (
        <div className="scroll">
          <table aria-label="Failed jobs">
            <thead>
              <tr>
                <th scope="col">Business</th>
                <th scope="col">What failed</th>
                <th scope="col">Error code</th>
                <th scope="col">When</th>
              </tr>
            </thead>
            <tbody>
              {data.map((job) => (
                <tr key={`${job.kind}-${job.id}`}>
                  <td>
                    <span className="line">
                      <Mark id={job.tenant_id} name={job.tenant_name} small />
                      <strong>{job.tenant_name}</strong>
                    </span>
                  </td>
                  <td>{KINDS[job.kind]}</td>
                  <td>
                    <code>{job.code}</code>
                  </td>
                  <td>{new Date(job.at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const LABELS: Record<string, string> = {
  inbound: "Incoming",
  outbound: "Outgoing",
  ai: "Assistant",
  documents: "Documents",
  celery: "Other",
  processed: "Processed",
  unresolved: "Not matched to a business",
  accepted: "Accepted",
  queued: "Waiting to send",
  succeeded: "Succeeded",
  failed: "Failed",
};
const label = (name: string) => LABELS[name] ?? (name.charAt(0).toUpperCase() + name.slice(1)).replaceAll("_", " ");

function Counts({ title, icon, counts }: { title: string; icon: IconName; counts: Record<string, number> }) {
  const found = Object.entries(counts);
  return (
    <div className="box">
      <h3>
        <Icon name={icon} /> {title}
      </h3>
      {found.length === 0 ? (
        <p>None.</p>
      ) : (
        <dl className="rows">
          {found.map(([name, total]) => (
            <div key={name}>
              <dt>{label(name)}</dt>
              <dd>{count(total)}</dd>
            </div>
          ))}
        </dl>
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
    <div className="box">
      <h3>
        <Icon name="warning" /> Longest wait
      </h3>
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

function Signal({ icon, ok, text }: { icon: IconName; ok: boolean; text: string }) {
  return (
    <div className="signal" data-ok={ok}>
      <Icon name={icon} />
      <p>{text}</p>
    </div>
  );
}

export function SystemHealth() {
  const { data, status } = useLoaded<Health>(api.platformHealth);
  return (
    <section aria-label="Health">
      <h2>Health</h2>
      {status}
      {data && (
        <>
          <div className="signals">
            <Signal icon="database" ok={data.database} text={`Database: ${up(data.database)}`} />
            <Signal icon="queue" ok={data.queue_broker} text={`Queue: ${up(data.queue_broker)}`} />
            <Signal
              icon="gear"
              ok={data.workers > 0}
              text={`Workers: ${data.workers > 0 ? `${data.workers} answering` : "none answering"}`}
            />
          </div>
          <div className="tiles">
            <Counts title="Jobs waiting" icon="queue" counts={data.queues} />
            <Counts title="Events from WhatsApp" icon="inbox" counts={data.events} />
            <Counts title="Outgoing messages" icon="send" counts={data.outbound} />
            <Counts title="Assistant answers" icon="bot" counts={data.runs} />
            <Oldest seconds={data.oldest_seconds} />
          </div>
        </>
      )}
    </section>
  );
}
