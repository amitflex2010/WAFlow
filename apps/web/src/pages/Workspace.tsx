import { useEffect, useState } from "react";
import { api, type Me, type Tenant } from "../services/api";
import { Assistant } from "./Assistant";
import { PlanAndUsage } from "./Billing";
import { Connection } from "./Connection";
import { Documents } from "./Documents";
import { Field, Form } from "./Form";
import { Inbox } from "./Inbox";
import { ModelKey } from "./ModelKey";
import { TopBar } from "./Shell";
import { Team } from "./Team";
import { Unanswered } from "./Unanswered";

export function Workspace({ me, onChange }: { me: Me; onChange: () => Promise<void> }) {
  const [tenant, setTenant] = useState<Tenant | null>(null);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);
  const can = (permission: string) => me.permissions.includes(permission);
  const active = me.active_tenant_id;
  const inbox = window.location.pathname === "/inbox" && can("conversations.read");

  useEffect(() => {
    setTenant(null);
    if (active) api.tenant().then(setTenant, (error: Error) => setProblem(error.message));
  }, [active]);

  async function run(action: () => Promise<unknown>) {
    setProblem("");
    try {
      await action();
      await onChange();
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  return (
    <>
      <TopBar>
        {can("conversations.read") && <a href={inbox ? "/" : "/inbox"}>{inbox ? "Setup" : "Inbox"}</a>}
        <span>{me.user.email}</span>
        {me.is_platform_admin && <a href="/admin">Super admin</a>}
        {me.memberships.length > 0 && (
          <select
            aria-label="Business"
            value={active ?? ""}
            onChange={(event) => run(() => api.switchTenant(event.target.value))}
          >
            {!active && <option value="">Choose a business</option>}
            {me.memberships.map((membership) => (
              <option key={membership.tenant_id} value={membership.tenant_id}>
                {membership.name}
              </option>
            ))}
          </select>
        )}
        <button type="button" onClick={() => run(() => api.logout())}>
          Sign out
        </button>
      </TopBar>
      <main>
        {problem && <p role="alert">{problem}</p>}
        {!active && <p>You are not working in any business yet.</p>}
        {tenant && inbox && (
          <>
            <h1>{tenant.name}</h1>
            <Inbox
              key={tenant.id}
              userId={me.user.id}
              canReply={can("whatsapp.send")}
              canAssign={can("conversations.assign")}
            />
          </>
        )}
        {tenant && !inbox && (
          <>
            <h1>{tenant.name}</h1>
            {tenant.status === "suspended" && <p role="alert">This business is suspended. Changes are turned off.</p>}
            {can("tenant.update") && (
              <section>
                <h2>Business profile</h2>
                <Form
                  key={tenant.id}
                  submit="Save business"
                  action={async (values) => {
                    setSaved(false);
                    setTenant(await api.updateTenant({ name: values.name, timezone: values.timezone }));
                    setSaved(true);
                    await onChange();
                  }}
                >
                  <Field label="Name" name="name" defaultValue={tenant.name} />
                  <Field label="Time zone" name="timezone" defaultValue={tenant.timezone} />
                </Form>
                {saved && <p role="status">Saved.</p>}
              </section>
            )}
            {can("billing.read") && <PlanAndUsage key={`b-${tenant.id}`} />}
            {can("whatsapp.read") && <Connection key={`w-${tenant.id}`} />}
            {can("knowledge.read") && <Documents key={`d-${tenant.id}`} canManage={can("knowledge.manage")} />}
            {can("knowledge.read") && <Unanswered key={`u-${tenant.id}`} canManage={can("knowledge.manage")} />}
            {can("agents.read") && <Assistant key={`a-${tenant.id}`} canManage={can("agents.manage")} />}
            {can("agents.manage") && <ModelKey key={`k-${tenant.id}`} />}
            {can("members.read") && <Team key={tenant.id} canManage={can("members.manage")} />}
          </>
        )}
      </main>
    </>
  );
}
