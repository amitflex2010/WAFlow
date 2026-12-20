import { useCallback, useEffect, useState } from "react";
import { ChangePassword } from "./pages/ChangePassword";
import { AcceptInvitation, ResetPassword } from "./pages/Links";
import { SignIn } from "./pages/SignIn";
import { SuperAdmin } from "./pages/SuperAdmin";
import { Workspace } from "./pages/Workspace";
import { ApiError, api, type Me } from "./services/api";

export function App() {
  const token = new URLSearchParams(window.location.search).get("token");
  if (token && window.location.pathname === "/reset-password") return <ResetPassword token={token} />;
  if (token && window.location.pathname === "/accept-invitation") return <AcceptInvitation token={token} />;
  return <Main />;
}

type State =
  { kind: "loading" } | { kind: "signed-out" } | { kind: "fault"; message: string } | { kind: "ready"; me: Me };

function Main() {
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(async () => {
    try {
      setState({ kind: "ready", me: await api.me() });
    } catch (error) {
      // Only a 401 means signed out; anything else is a fault to report.
      if (error instanceof ApiError && error.status === 401) setState({ kind: "signed-out" });
      else setState({ kind: "fault", message: (error as Error).message });
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (state.kind === "loading") return <p>Loading…</p>;
  if (state.kind === "signed-out") return <SignIn onDone={load} />;
  if (state.kind === "ready") return <SignedIn me={state.me} onChange={load} />;
  return (
    <main>
      <p role="alert">{state.message}</p>
      <button type="button" onClick={load}>
        Try again
      </button>
    </main>
  );
}

function SignedIn({ me, onChange }: { me: Me; onChange: () => Promise<void> }) {
  if (me.must_change_password) return <ChangePassword onDone={onChange} />;
  const adminPage = window.location.pathname === "/admin";
  if (adminPage && !me.is_platform_admin)
    return (
      <main className="narrow">
        <p role="alert">This page is for the super admin.</p>
        <a href="/">Go to your business</a>
      </main>
    );
  // A super admin who belongs to no business has nowhere else to go.
  if (me.is_platform_admin && (adminPage || me.memberships.length === 0))
    return <SuperAdmin me={me} onChange={onChange} />;
  return <Workspace me={me} onChange={onChange} />;
}
