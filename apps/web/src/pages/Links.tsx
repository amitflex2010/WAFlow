import { useState } from "react";
import { api } from "../services/api";
import { Field, Form } from "./Form";

/** The screens reached from a link in an email. */
export function ResetPassword({ token }: { token: string }) {
  const [done, setDone] = useState(false);
  return (
    <main className="narrow">
      <h1>Choose a new password</h1>
      {done ? (
        <p role="status">Password changed. You can sign in now.</p>
      ) : (
        <Form
          submit="Save password"
          action={async (values) => {
            await api.resetPassword(token, values.password);
            setDone(true);
          }}
        >
          <Field label="New password" name="password" type="password" autoComplete="new-password" minLength={10} />
        </Form>
      )}
      <a href="/">Go to sign in</a>
    </main>
  );
}

export function AcceptInvitation({ token }: { token: string }) {
  const [done, setDone] = useState(false);
  return (
    <main className="narrow">
      <h1>Join the team</h1>
      {done ? (
        <p role="status">You have joined.</p>
      ) : (
        <Form
          submit="Accept invitation"
          action={async (values) => {
            await api.acceptInvitation({
              token,
              full_name: values.full_name || undefined,
              password: values.password || undefined,
            });
            setDone(true);
          }}
        >
          <p>
            New here? Enter your name and choose a password. Already have an account? Sign in first, then leave these
            empty.
          </p>
          <Field label="Your name" name="full_name" autoComplete="name" required={false} />
          <Field
            label="Password"
            name="password"
            type="password"
            autoComplete="new-password"
            minLength={10}
            required={false}
          />
        </Form>
      )}
      <a href="/">{done ? "Open your workspace" : "Go to sign in"}</a>
    </main>
  );
}
