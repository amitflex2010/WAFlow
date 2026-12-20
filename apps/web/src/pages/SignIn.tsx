import { useState } from "react";
import { api } from "../services/api";
import { Field, Form } from "./Form";

type Screen = "sign-in" | "forgot";

export function SignIn({ onDone }: { onDone: () => Promise<void> }) {
  const [screen, setScreen] = useState<Screen>("sign-in");
  const [sent, setSent] = useState(false);

  if (screen === "forgot")
    return (
      <main className="narrow">
        <h1>Reset your password</h1>
        {sent ? (
          <p role="status">If that email has an account, a reset link is on its way.</p>
        ) : (
          <Form
            submit="Send reset link"
            action={async (values) => {
              await api.forgotPassword(values.email);
              setSent(true);
            }}
          >
            <Field label="Email" name="email" type="email" autoComplete="email" />
          </Form>
        )}
        <button type="button" onClick={() => setScreen("sign-in")}>
          Back to sign in
        </button>
      </main>
    );

  return (
    <main className="narrow">
      <h1>WAFlow AI</h1>
      <Form
        submit="Sign in"
        action={async (values) => {
          await api.login(values.email, values.password);
          await onDone();
        }}
      >
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field label="Password" name="password" type="password" autoComplete="current-password" />
      </Form>
      <button type="button" onClick={() => setScreen("forgot")}>
        Forgot password
      </button>
    </main>
  );
}
