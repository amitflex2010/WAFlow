import { useState } from "react";
import { api } from "../services/api";
import { Field, Form } from "./Form";
import { Icon } from "./Icon";
import { SignInArt } from "./SignInArt";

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
    <main className="landing">
      <div className="pitch">
        <SignInArt />
        <p className="headline">Your customers ask on WhatsApp. Your own documents answer.</p>
        <ul>
          <li>
            <Icon name="doc" /> Answers from the files each business uploads
          </li>
          <li>
            <Icon name="team" /> Hands over to your team when a person is needed
          </li>
          <li>
            <Icon name="lock" /> Every business sees only its own information
          </li>
        </ul>
      </div>
      <div className="entry">
        <h1>WAFlow AI</h1>
        <p className="quiet">Sign in to your account.</p>
        <Form
          submit="Sign in"
          icon="signIn"
          action={async (values) => {
            await api.login(values.email, values.password);
            await onDone();
          }}
        >
          <Field label="Email" name="email" type="email" autoComplete="email" icon="mail" />
          <Field label="Password" name="password" type="password" autoComplete="current-password" icon="lock" />
        </Form>
        <button type="button" className="link" onClick={() => setScreen("forgot")}>
          Forgot password
        </button>
      </div>
    </main>
  );
}
