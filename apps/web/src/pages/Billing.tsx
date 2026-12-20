import { useCallback, useEffect, useState } from "react";
import { api, type Billing, type Payment, type Plan } from "../services/api";
import { Field, Form } from "./Form";
import { Icon, type IconName } from "./Icon";

export const rupees = (paise: number) => `₹${(paise / 100).toLocaleString("en-IN")}`;
const paise = (value: string) => Math.round(Number(value) * 100);
const optional = (value: string) => (value.trim() === "" ? null : Number(value));
const count = (n: number) => n.toLocaleString("en-US");

function warningFor(found: Billing): string {
  if (found.status === "expired" || found.status === "cancelled")
    return "Your plan has ended. New chats wait for your team.";
  if (found.warning === "reached") return "The limit is reached. New chats wait for your team in the inbox.";
  if (found.warning === "near") return "Most of this month's AI conversations are used.";
  return "";
}

function Stat({ icon, label, value }: { icon: IconName; label: string; value: number }) {
  return (
    <div className="stat">
      <Icon name={icon} />
      <dt>{label}</dt>
      <dd>{count(value)}</dd>
    </div>
  );
}

function Usage({ found, whose = "your own" }: { found: Billing; whose?: string }) {
  return (
    <>
      <div className="plan">
        <p className="plan-name">
          {found.plan
            ? `${found.plan.name}, ${rupees(found.plan.price_minor_units)} a month`
            : "No plan yet, so there is no limit."}
        </p>
        {found.period_end && <p className="pill">Paid until {new Date(found.period_end).toLocaleDateString()}</p>}
        {found.limit !== null && (
          <progress
            aria-label="AI conversations used"
            value={found.used}
            max={found.limit}
            data-warning={found.warning ?? undefined}
          />
        )}
        <p>
          {found.limit === null
            ? `${count(found.used)} AI conversations used this month`
            : `${count(found.used)} of ${count(found.limit)} AI conversations used this month`}
        </p>
      </div>
      <dl className="stats">
        <Stat icon="inbox" label="Messages received" value={found.whatsapp.received} />
        <Stat icon="send" label="Messages sent" value={found.whatsapp.sent} />
        <Stat icon="doc" label="Templates sent" value={found.whatsapp.templates} />
        <Stat icon="bot" label="Tokens on the shared key" value={found.tokens.shared} />
        <Stat icon="key" label={`Tokens on ${whose} key`} value={found.tokens.own} />
      </dl>
    </>
  );
}

const receipt = (payment: Payment) =>
  `Receipt ${payment.receipt_number} · ${new Date(payment.paid_at).toLocaleDateString()} · ${rupees(
    payment.amount_minor_units,
  )} · ${payment.months} month(s) · ${payment.method} ${payment.reference} · ${payment.status}`;

/** What a business sees about its own plan. */
export function PlanAndUsage() {
  const [found, setFound] = useState<Billing | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    api.billing().then(setFound, (error: Error) => setProblem(error.message));
  }, []);

  const warning = found ? warningFor(found) : "";
  return (
    <section aria-label="Plan and usage">
      <h2>Plan and usage</h2>
      {problem && <p role="alert">{problem}</p>}
      {warning && <p role="alert">{warning}</p>}
      {found && (
        <>
          <Usage found={found} />
          <p className="quiet">Meta charges for WhatsApp messages separately.</p>
          {found.payments.length > 0 && (
            <details>
              <summary>Receipts ({found.payments.length})</summary>
              <ul>
                {found.payments.map((payment) => (
                  <li key={payment.id}>{receipt(payment)}</li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}

function Confirmed({ summary, yes, action }: { summary: string; yes: string; action: () => void }) {
  return (
    <details>
      <summary>{summary}</summary>
      <button type="button" onClick={action}>
        {yes}
      </button>
    </details>
  );
}

/** The super admin's view of one business's money. Loads only when opened. */
function TenantPayments({ tenantId }: { tenantId: string }) {
  const [found, setFound] = useState<Billing | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    try {
      const [billing, offered] = await Promise.all([api.tenantBilling(tenantId), api.plans()]);
      setFound(billing);
      setPlans(offered.filter((plan) => plan.active));
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, [tenantId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function change(action: () => Promise<unknown>, done: string) {
    setMessage("");
    setProblem("");
    try {
      await action();
      setMessage(done);
    } catch (error) {
      setProblem((error as Error).message);
    }
    await load();
  }

  return (
    <>
      {problem && <p role="alert">{problem}</p>}
      {message && <p role="status">{message}</p>}
      {!found && !problem && <p>Loading…</p>}
      {found && (
        <>
          <p>Status: {found.status}</p>
          <Usage found={found} whose="their own" />
          <Form
            submit="Record payment"
            resetOnDone
            action={async (values) => {
              setMessage("");
              await api.recordPayment(tenantId, {
                plan_id: values.plan_id,
                months: Number(values.months),
                amount_minor_units: paise(values.amount),
                method: values.method,
                reference: values.reference,
              });
              setMessage("Payment recorded.");
              await load();
            }}
          >
            <label>
              Plan
              <select name="plan_id" required defaultValue={found.plan?.id}>
                {plans.map((plan) => (
                  <option key={plan.id} value={plan.id}>
                    {plan.name}, {rupees(plan.price_minor_units)} a month
                  </option>
                ))}
              </select>
            </label>
            <Field label="Months" name="months" type="number" min={1} max={24} defaultValue={1} />
            <Field label="Amount received (₹)" name="amount" type="number" min={0} step="0.01" />
            <label>
              Paid by
              <select name="method" defaultValue="upi">
                <option value="upi">UPI</option>
                <option value="bank">Bank transfer</option>
                <option value="cash">Cash</option>
                <option value="other">Other</option>
                <option value="complimentary">Free of charge</option>
              </select>
            </label>
            <Field label="Reference" name="reference" maxLength={100} autoComplete="off" />
          </Form>
          <ul>
            {found.payments.map((payment) => (
              <li key={payment.id}>
                {receipt(payment)}
                {payment.status === "paid" && (
                  <Confirmed
                    summary={`Refund receipt ${payment.receipt_number}`}
                    yes="Yes, mark refunded"
                    action={() => change(() => api.refundPayment(tenantId, payment.id), "Marked as refunded.")}
                  />
                )}
              </li>
            ))}
          </ul>
          {found.status === "active" && (
            <Confirmed
              summary="Cancel this plan"
              yes="Yes, cancel the plan"
              action={() => change(() => api.cancelPlan(tenantId), "Plan cancelled.")}
            />
          )}
        </>
      )}
    </>
  );
}

export function PaymentsPanel({ tenantId }: { tenantId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(event) => setOpen((event.target as HTMLDetailsElement).open)}>
      <summary>Plan and payments</summary>
      {open && <TenantPayments tenantId={tenantId} />}
    </details>
  );
}

function PlanFields({ plan }: { plan?: Plan }) {
  return (
    <>
      <Field label="Plan name" name="name" defaultValue={plan?.name} />
      <Field
        label="Price a month (₹)"
        name="price"
        type="number"
        min={0}
        step="0.01"
        defaultValue={plan && plan.price_minor_units / 100}
      />
      <Field
        label="AI conversations a month (empty for no limit)"
        name="conversations"
        type="number"
        min={0}
        required={false}
        defaultValue={plan?.included_ai_conversations ?? ""}
      />
      <Field
        label="Agents (empty for no limit)"
        name="agents"
        type="number"
        min={0}
        required={false}
        defaultValue={plan?.max_agents ?? ""}
      />
    </>
  );
}

const planValues = (values: Record<string, string>) => ({
  name: values.name,
  price_minor_units: paise(values.price),
  included_ai_conversations: optional(values.conversations),
  max_agents: optional(values.agents),
});

export function Plans() {
  const [plans, setPlans] = useState<Plan[] | null>(null);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    try {
      setPlans(await api.plans());
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function saved(action: () => Promise<unknown>) {
    setMessage("");
    await action();
    setMessage("Plan saved.");
    await load();
  }

  return (
    <section aria-label="Plans">
      <h2>Plans</h2>
      {problem && <p role="alert">{problem}</p>}
      {message && <p role="status">{message}</p>}
      {!plans && !problem && <p>Loading…</p>}
      <ul className="cards">
        {plans?.map((plan) => (
          <li className="tenant" key={plan.id}>
            <h3>{plan.name}</h3>
            <p className="price">
              <strong>{rupees(plan.price_minor_units)}</strong> a month
            </p>
            <ul className="ticks">
              <li>
                <Icon name="check" /> {plan.included_ai_conversations ?? "Unlimited"} AI conversations a month
              </li>
              <li>
                <Icon name="check" /> {plan.max_agents ?? "Unlimited"} {plan.max_agents === 1 ? "agent" : "agents"}
              </li>
            </ul>
            <p className="pill" data-off={!plan.active || undefined}>
              {plan.active ? "Offered" : "Not offered"}
            </p>
            <details>
              <summary>Change</summary>
              <Form submit="Save plan" action={(values) => saved(() => api.changePlan(plan.id, planValues(values)))}>
                <PlanFields plan={plan} />
              </Form>
              <button
                type="button"
                onClick={() =>
                  saved(() => api.changePlan(plan.id, { active: !plan.active })).catch((e) => setProblem(e.message))
                }
              >
                {plan.active ? "Stop offering this plan" : "Offer this plan again"}
              </button>
            </details>
          </li>
        ))}
      </ul>
      <details>
        <summary>
          <Icon name="plus" /> Add a plan
        </summary>
        <Form
          submit="Add plan"
          resetOnDone
          action={(values) =>
            saved(() =>
              api.createPlan({
                code: values.code,
                ...planValues(values),
              }),
            )
          }
        >
          <Field label="Code (small letters)" name="code" pattern="[a-z0-9\-]{1,40}" />
          <PlanFields />
        </Form>
      </details>
    </section>
  );
}
