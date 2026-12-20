import type { ReactNode } from "react";
import { mark } from "../services/attention";

/** The top bar of every signed-in screen: the name, that screen's navigation, and who is signed in. */
export function TopBar({ nav, children }: { nav?: ReactNode; children: ReactNode }) {
  return (
    <header className="bar">
      <span className="brand">WAFlow AI</span>
      {nav}
      <div className="account">{children}</div>
    </header>
  );
}

/** A business's painted mark, the same on every screen. Its name is always written beside it. */
export function Mark({ id, name, small }: { id: string; name: string; small?: boolean }) {
  const { letters, colour } = mark(id, name);
  return (
    <span className={small ? "mark small" : "mark"} style={{ background: colour }} aria-hidden="true">
      {letters}
    </span>
  );
}
