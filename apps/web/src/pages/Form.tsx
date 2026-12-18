import { type FormEvent, type InputHTMLAttributes, type ReactNode, useState } from "react";

export function Field({ label, ...input }: { label: string } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label>
      {label}
      <input required {...input} />
    </label>
  );
}

/** A form that sends its named fields, stays disabled while sending, and shows what went wrong. */
export function Form(props: {
  action: (values: Record<string, string>) => Promise<unknown>;
  submit: string;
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
        {props.submit}
      </button>
    </form>
  );
}
