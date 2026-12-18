import { useState } from "react";
import { api, type Registration } from "../services/api";
import { Field, Form } from "./Form";

const INDUSTRIES = [
  ["salon", "Salon"],
  ["healthcare", "Healthcare clinic"],
  ["gym", "Gym"],
  ["real_estate", "Real estate"],
  ["education", "Education"],
];

type Screen = "sign-in" | "register" | "forgot";

export function SignIn({ onDone }: { onDone: () => Promise<void> }) {
  const [screen, setScreen] = useState<Screen>("sign-in");
  const [sent, setSent] = useState(false);

  if (screen === "register")
    return (
      <main>
        <h1>Create your business account</h1>
        <Form
          submit="Create account"
          action={async (values) => {
            await api.register({
              ...(values as unknown as Registration),
              timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
            });
            await onDone();
          }}
        >
          <Field label="Your name" name="full_name" autoComplete="name" />
          <Field label="Business name" name="business_name" autoComplete="organization" />
          <label>
            Industry
            <select name="industry">
              {INDUSTRIES.map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <Field label="Email" name="email" type="email" autoComplete="email" />
          <Field label="Password" name="password" type="password" autoComplete="new-password" minLength={10} />
        </Form>
        <button type="button" onClick={() => setScreen("sign-in")}>
          I already have an account
        </button>
      </main>
    );

  if (screen === "forgot")
    return (
      <main>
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
    <main>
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
      <button type="button" onClick={() => setScreen("register")}>
        Create a business account
      </button>
      <button type="button" onClick={() => setScreen("forgot")}>
        Forgot password
      </button>
    </main>
  );
}
