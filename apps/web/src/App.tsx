import { useCallback, useEffect, useState } from "react";
import { AcceptInvitation, ResetPassword } from "./pages/Links";
import { SignIn } from "./pages/SignIn";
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
  if (state.kind === "ready") return <Workspace me={state.me} onChange={load} />;
  return (
    <main>
      <p role="alert">{state.message}</p>
      <button type="button" onClick={load}>
        Try again
      </button>
    </main>
  );
}
