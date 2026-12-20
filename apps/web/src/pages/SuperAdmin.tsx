import { useCallback, useEffect, useState } from "react";
import { api, type Me, type TenantDetail, type TenantUsage, type WhatsAppDetails } from "../services/api";
import { attention } from "../services/attention";
import { PaymentsPanel, Plans } from "./Billing";
import { Field, Form } from "./Form";
import { BusinessStatus, Icon, type IconName, WhatsAppStatus } from "./Icon";

import { FailedJobs, Overview, SystemHealth } from "./Operations";
import { QualityPanel } from "./Quality";
import { Mark, TopBar } from "./Shell";

function WhatsAppFields({ required }: { required: boolean }) {
  return (
    <>
      <Field label="WhatsApp business account ID" name="waba_id" inputMode="numeric" required={required} />
      <Field label="Phone number ID" name="phone_number_id" inputMode="numeric" required={required} />
      <Field label="Access token" name="access_token" type="password" autoComplete="off" required={required} />
    </>
  );
}

const details = (values: Record<string, string>): WhatsAppDetails => ({
  waba_id: values.waba_id,
  phone_number_id: values.phone_number_id,
  access_token: values.access_token,
});

type RowProps = { tenant: TenantDetail; usage: TenantUsage | null; reload: () => Promise<void> };

function TenantRow({ tenant, usage, reload }: RowProps) {
  const [message, setMessage] = useState("");
  const { level, reason } = attention(tenant, usage);
  return (
    <li className={level === "Act now" ? "tenant needs-action" : "tenant"}>
      <div className="who">
        <Mark id={tenant.id} name={tenant.name} />
        <div>
          <h3>{tenant.name}</h3>
          <strong className="level" data-level={level}>
            {level}
          </strong>
        </div>
      </div>
      <p>{reason}</p>
      {usage && (
        <dl className="figures">
          <div>
            <dt>Waiting</dt>
            <dd>{usage.chats_waiting.toLocaleString("en-US")}</dd>
          </div>
          <div>
            <dt>Failed, 24 h</dt>
            <dd>{usage.failures.toLocaleString("en-US")}</dd>
          </div>
          <div>
            <dt>Messages, 24 h</dt>
            <dd>{usage.messages_in.toLocaleString("en-US")}</dd>
          </div>
        </dl>
      )}
      <p className="quiet line">
        <BusinessStatus status={tenant.status} />
        <span>{tenant.admin?.email ?? "No admin"}</span>
        {tenant.admin?.must_change_password && (
          <span className="pill" data-off>
            Temporary password not changed
          </span>
        )}
      </p>
      <p className="quiet line">
        <WhatsAppStatus status={tenant.whatsapp?.connection_status} />
        <span>{tenant.whatsapp ? tenant.whatsapp.display_phone_number : "WhatsApp"}</span>
      </p>
      {message && <p role="status">{message}</p>}
      <details className="manage">
        <summary>
          <Icon name="gear" /> Manage
        </summary>
        <details>
          <summary>{tenant.whatsapp ? "Replace WhatsApp details" : "Connect WhatsApp"}</summary>
          <Form
            submit="Save WhatsApp"
            resetOnDone
            action={async (values) => {
              setMessage("");
              await api.connectWhatsApp(tenant.id, details(values));
              setMessage("WhatsApp connected.");
              await reload();
            }}
          >
            <WhatsAppFields required />
          </Form>
        </details>
        <PaymentsPanel tenantId={tenant.id} />
        <QualityPanel tenantId={tenant.id} />
        {tenant.whatsapp && (
          <details>
            <summary>Disconnect WhatsApp</summary>
            <p>Messages will stop and the stored token is deleted.</p>
            <button
              type="button"
              className="danger"
              onClick={async () => {
                setMessage("");
                try {
                  await api.disconnectWhatsApp(tenant.id);
                  setMessage("WhatsApp disconnected.");
                } catch (error) {
                  setMessage((error as Error).message);
                }
                await reload();
              }}
            >
              Yes, disconnect
            </button>
          </details>
        )}
        <details key={tenant.status}>
          <summary>{tenant.status === "suspended" ? "Reactivate this business" : "Suspend this business"}</summary>
          <p>
            {tenant.status === "suspended"
              ? "The assistant and the team can work again. Messages that failed meanwhile are not resent."
              : "Nothing is sent and nothing can be changed. Incoming messages are still kept."}
          </p>
          <Form
            submit={tenant.status === "suspended" ? "Reactivate" : "Suspend"}
            resetOnDone
            action={async (values) => {
              setMessage("");
              await api.setTenantStatus(
                tenant.id,
                tenant.status === "suspended" ? "active" : "suspended",
                values.reason,
              );
              await reload();
            }}
          >
            <Field label="Reason" name="reason" maxLength={500} autoComplete="off" />
          </Form>
        </details>
        {tenant.admin && (
          <details>
            <summary>Set a new temporary password</summary>
            <Form
              submit="Set password"
              resetOnDone
              action={async (values) => {
                setMessage("");
                await api.resetAdminPassword(tenant.id, values.password);
                setMessage("Temporary password set. They have been signed out.");
                await reload();
              }}
            >
              <Field
                label="New temporary password"
                name="password"
                type="password"
                autoComplete="new-password"
                minLength={10}
              />
            </Form>
          </details>
        )}
      </details>
    </li>
  );
}

const VIEWS: [string, IconName][] = [
  ["Tenants", "shop"],
  ["Plans", "plan"],
  ["Overview", "chart"],
  ["Failed jobs", "warning"],
  ["Health", "pulse"],
];

export function SuperAdmin({ me, onChange }: { me: Me; onChange: () => Promise<void> }) {
  const [tenants, setTenants] = useState<TenantDetail[]>([]);
  const [usage, setUsage] = useState<Map<string, TenantUsage>>(new Map());
  const [message, setMessage] = useState("");
  const [warning, setWarning] = useState("");
  const [problem, setProblem] = useState("");
  const [view, setView] = useState("Tenants");

  const load = useCallback(async () => {
    try {
      // The list matters more than its figures: it is shown even when they cannot be loaded.
      const [found, figures] = await Promise.all([api.tenants(), api.platformUsage(1).catch(() => null)]);
      setTenants(found);
      setUsage(new Map(figures?.tenants?.map((t) => [t.id, t])));
      setProblem("");
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const rank = (tenant: TenantDetail) => attention(tenant, usage.get(tenant.id) ?? null).rank;
  const ordered = [...tenants].sort((a, b) => rank(b) - rank(a) || a.name.localeCompare(b.name));

  return (
    <>
      <TopBar
        nav={
          <nav aria-label="Platform">
            {VIEWS.map(([name, icon]) => (
              <button
                key={name}
                type="button"
                aria-current={view === name ? "page" : undefined}
                onClick={() => setView(name)}
              >
                <Icon name={icon} />
                {name}
              </button>
            ))}
          </nav>
        }
      >
        <span>{me.user.email}</span>
        {me.memberships.length > 0 && <a href="/">My business</a>}
        <button type="button" onClick={() => api.logout().then(onChange)}>
          <Icon name="signOut" />
          Sign out
        </button>
      </TopBar>
      <main className="wide">
        <h1>Super admin</h1>
        {view === "Plans" && <Plans />}
        {view === "Overview" && <Overview />}
        {view === "Failed jobs" && <FailedJobs />}
        {view === "Health" && <SystemHealth />}
        {view === "Tenants" && (
          <>
            {problem && <p role="alert">{problem}</p>}

            <section className="plain">
              <h2>Tenants</h2>
              <p className="quiet">The ones that need you come first.</p>
              <ul className="cards">
                {ordered.map((tenant) => (
                  <TenantRow key={tenant.id} tenant={tenant} usage={usage.get(tenant.id) ?? null} reload={load} />
                ))}
              </ul>
            </section>
            <section aria-label="Add a tenant">
              <h2>Add a tenant</h2>
              <details>
                <summary>
                  <Icon name="plus" /> New business details
                </summary>
                <Form
                  submit="Create tenant"
                  icon="plus"
                  resetOnDone
                  action={async (values) => {
                    setMessage("");
                    setWarning("");
                    const wantsWhatsApp = values.waba_id || values.phone_number_id || values.access_token;
                    const created = await api.createTenant({
                      name: values.name,
                      timezone: values.timezone,
                      admin: { full_name: values.full_name, email: values.email, password: values.password },
                      ...(wantsWhatsApp ? { whatsapp: details(values) } : {}),
                    });
                    setMessage("Tenant created.");
                    if (created.whatsapp_error)
                      setWarning(
                        `WhatsApp was not connected: ${created.whatsapp_error} Correct it on the tenant below.`,
                      );
                    await load();
                  }}
                >
                  <Field label="Business name" name="name" autoComplete="off" />
                  <Field
                    label="Time zone"
                    name="timezone"
                    defaultValue={Intl.DateTimeFormat().resolvedOptions().timeZone}
                  />
                  <h3>Tenant admin</h3>
                  <Field label="Admin name" name="full_name" autoComplete="off" />
                  <Field label="Admin email" name="email" type="email" autoComplete="off" />
                  <Field
                    label="Temporary password"
                    name="password"
                    type="password"
                    autoComplete="new-password"
                    minLength={10}
                  />
                  <h3>WhatsApp (can be added later)</h3>
                  <WhatsAppFields required={false} />
                </Form>
              </details>
              {message && <p role="status">{message}</p>}
              {warning && <p role="alert">{warning}</p>}
            </section>
          </>
        )}
      </main>
    </>
  );
}
