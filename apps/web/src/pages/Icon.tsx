/** Line icons drawn for this app, one stroke and weight. Always decoration: the words beside them name things. */

const PATHS = {
  home: "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
  doc: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
  bot: "M5 8h14v11H5zM12 4v4M12 4h.01M9 13h.01M15 13h.01M10 16h4M2 12v3M22 12v3",
  team: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14a6.5 6.5 0 0 1 3.5 6",
  gear: "M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9L7 7M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1",
  inbox: "M3 13l3-8h12l3 8v7H3zM3 13h5l1.5 3h5l1.5-3h5",
  shop: "M4 9l1.5-5h13L20 9M4 9h16M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0M5 12v8h14v-8",
  plan: "M3 6h18v12H3zM3 10h18M7 15h4",
  chart: "M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6",
  warning: "M12 4l9 16H3zM12 10v4M12 17h.01",
  pulse: "M3 12h4l3-7 4 14 3-7h4",
  upload: "M12 16V4M7 9l5-5 5 5M4 16v4h16v-4",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  retry: "M20 11a8 8 0 1 0-2.3 6.2M20 4v7h-7",
  send: "M21 3L3 11l7 3 3 7zM10 14l5-5",
  mail: "M3 6h18v12H3zM3 7l9 7 9-7",
  lock: "M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3",
  signIn: "M10 4h9v16h-9M3 12h11M10 8l4 4-4 4",
  signOut: "M14 4H5v16h9M10 12h11M17 8l4 4-4 4",
  check: "M4 12.5l5 5L20 6.5",
  cross: "M6 6l12 12M18 6L6 18",
  plus: "M12 5v14M5 12h14",
  database: "M4 6c0-4 16-4 16 0s-16 4-16 0zM4 6v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0",
  queue: "M4 6h16M4 12h16M4 18h10",
  chat: "M4 5h16v11H10l-5 4v-4H4z",
  key: "M8 15a4 4 0 1 1 3.9-5H21v4h-3v-2h-2v2h-4.100A4 4 0 0 1 8 15z",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

/** Green tick or red cross. The shape differs too, so it does not rest on colour alone. */
export function StatusIcon({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="status" role="img" aria-label={label} title={label} data-ok={ok}>
      <Icon name={ok ? "check" : "cross"} />
      <span className="sr">{label}</span>
    </span>
  );
}

const named = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);

export function BusinessStatus({ status }: { status: string }) {
  return <StatusIcon ok={status === "active"} label={named(status)} />;
}

export function WhatsAppStatus({ status }: { status: string | null | undefined }) {
  const label =
    status === "token_invalid" ? "WhatsApp token rejected" : `WhatsApp ${status ? status : "not connected"}`;
  return <StatusIcon ok={status === "connected"} label={label} />;
}
