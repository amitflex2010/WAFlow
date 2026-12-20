import { api } from "../services/api";
import { Field, Form } from "./Form";

/** Shown instead of everything else while the password is one somebody else chose. */
export function ChangePassword({ onDone }: { onDone: () => Promise<void> }) {
  return (
    <main className="narrow">
      <h1>Choose your own password</h1>
      <p>Your password was set for you. Change it to continue.</p>
      <Form
        submit="Change password"
        action={async (values) => {
          await api.changePassword(values.current_password, values.new_password);
          await onDone();
        }}
      >
        <Field label="Current password" name="current_password" type="password" autoComplete="current-password" />
        <Field label="New password" name="new_password" type="password" autoComplete="new-password" minLength={10} />
      </Form>
      <button type="button" onClick={() => api.logout().then(onDone)}>
        Sign out
      </button>
    </main>
  );
}
