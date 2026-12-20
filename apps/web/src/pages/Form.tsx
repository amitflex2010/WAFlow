import { type FormEvent, type InputHTMLAttributes, type ReactNode, useState } from "react";
import { Icon, type IconName } from "./Icon";

type FieldProps = { label: string; icon?: IconName } & InputHTMLAttributes<HTMLInputElement>;

export function Field({ label, icon, ...input }: FieldProps) {
  return (
    <label>
      {label}
      <span className={icon ? "with-icon" : "plain"}>
        {icon && <Icon name={icon} />}
        <input required {...input} />
      </span>
    </label>
  );
}

/** A form that sends its named fields, stays disabled while sending, and shows what went wrong. */
export function Form(props: {
  action: (values: Record<string, string>) => Promise<unknown>;
  submit: string;
  icon?: IconName;
  children: ReactNode;
  resetOnDone?: boolean;
}) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setProblem("");
    setBusy(true);
    try {
      await props.action(Object.fromEntries(new FormData(form)) as Record<string, string>);
      if (props.resetOnDone) form.reset();
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit}>
      {props.children}
      {problem && <p role="alert">{problem}</p>}
      <button type="submit" disabled={busy}>
        {props.icon && <Icon name={props.icon} />}
        {props.submit}
      </button>
    </form>
  );
}
