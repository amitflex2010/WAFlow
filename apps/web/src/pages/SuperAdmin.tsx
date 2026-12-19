import { useCallback, useEffect, useState } from "react";
import { api, type Me, type TenantDetail, type WhatsAppDetails } from "../services/api";
import { PaymentsPanel, Plans } from "./Billing";
import { Field, Form } from "./Form";
import { FailedJobs, Overview, SystemHealth } from "./Operations";
import { QualityPanel } from "./Quality";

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

function TenantRow({ tenant, reload }: { tenant: TenantDetail; reload: () => Promise<void> }) {
  const [message, setMessage] = useState("");
  return (
    <li className="tenant">
      <h3>{tenant.name}</h3>
      <p>
        <span>{tenant.status}</span> · <span>{tenant.admin?.email ?? "No admin"}</span>
        {tenant.admin?.must_change_password && <span> · has not changed the temporary password</span>}
      </p>
      <p>
        {tenant.whatsapp
          ? `WhatsApp ${tenant.whatsapp.display_phone_number} (${tenant.whatsapp.connection_status})`
          : "WhatsApp not connected"}
      </p>
      {message && <p role="status">{message}</p>}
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
            await api.setTenantStatus(tenant.id, tenant.status === "suspended" ? "active" : "suspended", values.reason);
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
    </li>
  );
}

export function SuperAdmin({ me, onChange }: { me: Me; onChange: () => Promise<void> }) {
  const [tenants, setTenants] = useState<TenantDetail[]>([]);
  const [message, setMessage] = useState("");
  const [warning, setWarning] = useState("");
  const [problem, setProblem] = useState("");
  const [view, setView] = useState("Tenants");

  const load = useCallback(async () => {
    try {
      setTenants(await api.tenants());
      setProblem("");
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <main>
      <header>
        <span>{me.user.email}</span>
        {me.memberships.length > 0 && <a href="/">My business</a>}
        <button type="button" onClick={() => api.logout().then(onChange)}>
          Sign out
        </button>
      </header>
      <h1>Super admin</h1>
      <nav aria-label="Platform">
        {["Tenants", "Plans", "Overview", "Failed jobs", "Health"].map((name) => (
          <button
            key={name}
            type="button"
            aria-current={view === name ? "page" : undefined}
            onClick={() => setView(name)}
          >
            {name}
          </button>
        ))}
      </nav>
      {view === "Plans" && <Plans />}
      {view === "Overview" && <Overview />}
      {view === "Failed jobs" && <FailedJobs />}
      {view === "Health" && <SystemHealth />}
      {view === "Tenants" && (
        <>
          {problem && <p role="alert">{problem}</p>}

          <section aria-label="Add a tenant">
            <h2>Add a tenant</h2>
            <Form
              submit="Create tenant"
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
                  setWarning(`WhatsApp was not connected: ${created.whatsapp_error} Correct it on the tenant below.`);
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
            {message && <p role="status">{message}</p>}
            {warning && <p role="alert">{warning}</p>}
          </section>

          <section>
            <h2>Tenants</h2>
            <ul>
              {tenants.map((tenant) => (
                <TenantRow key={tenant.id} tenant={tenant} reload={load} />
              ))}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}
