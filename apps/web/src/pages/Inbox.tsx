import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api, type Conversation, type ConversationDetail, type Staff, type ThreadMessage } from "../services/api";
import { Form } from "./Form";

const POLL_MS = 5000;
const MOST_MESSAGES = 500;

const STATUS: Record<string, string> = {
  open: "New",
  ai_active: "With the assistant",
  human_required: "Needs a person",
  human_active: "With staff",
  resolved: "Finished",
  closed: "Finished",
};
const REASONS: Record<string, string> = {
  complaint: "a complaint",
  sensitive: "a sensitive question",
  staff: "taken by staff",
  reply_limit: "too many automatic replies in an hour",
  plan_limit: "the plan's AI conversations are used up or the plan has ended",
};
const BLOCKED: Record<string, string> = {
  conversation_closed: "This conversation is finished.",
  no_recipient: "There is no phone number to reply to.",
  recipient_opted_out: "This person has opted out of messages.",
  window_closed: "WhatsApp allows a reply only within 24 hours of the customer's last message.",
  whatsapp_disconnected: "This number is not connected.",
  whatsapp_token_invalid: "Meta rejected the access token. The number must be reconnected.",
};
const SHOW: Record<string, Record<string, string>> = {
  all: {},
  needs: { status: "human_required" },
  mine: { assigned: "me" },
  free: { assigned: "none" },
};

const nameOf = (c: Conversation) => c.contact.display_name ?? c.contact.phone_e164 ?? "Unknown";
const when = (value: string) => new Date(value).toLocaleString();

function sender(message: ThreadMessage, customer: string) {
  if (message.source === "customer") return customer;
  if (message.source === "ai") return "Assistant";
  return message.sent_by ?? "Staff";
}

type Props = { userId: string; canReply: boolean; canAssign: boolean };

export function Inbox(props: Props) {
  const [selected, setSelected] = useState<string | null>(null);
  return selected ? (
    <Thread key={selected} id={selected} onBack={() => setSelected(null)} {...props} />
  ) : (
    <List onOpen={setSelected} />
  );
}

/** Load now and every few seconds. An answer that arrives after the question changed is dropped. */
function usePolled<T>(fetcher: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState("");
  const [round, setRound] = useState(0);

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new round means load again
  useEffect(() => {
    let live = true;
    const load = () =>
      fetcher().then(
        (found) => {
          if (!live) return;
          setData(found);
          setProblem("");
        },
        (error: Error) => live && setProblem(error.message),
      );
    void load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [fetcher, round]);

  const reload = useCallback(() => setRound((n) => n + 1), []);
  return { data, problem, reload };
}

function List({ onOpen }: { onOpen: (id: string) => void }) {
  const [show, setShow] = useState("all");
  const [search, setSearch] = useState("");
  const fetcher = useCallback(
    () => api.conversations({ ...SHOW[show], ...(search ? { q: search } : {}) }),
    [show, search],
  );
  const { data, problem } = usePolled(fetcher);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSearch(String(new FormData(event.currentTarget).get("q")).trim());
  }

  return (
    <section aria-label="Inbox">
      <h2>Inbox</h2>
      {problem && <p role="alert">{problem}</p>}
      <label>
        Show
        <select value={show} onChange={(event) => setShow(event.target.value)}>
          <option value="all">All conversations</option>
          <option value="needs">Needs a person</option>
          <option value="mine">Assigned to me</option>
          <option value="free">Unassigned</option>
        </select>
      </label>
      <form onSubmit={submit}>
        <label>
          Search by name or number
          <input type="search" name="q" maxLength={100} />
        </label>
      </form>
      {data?.length === 0 && <p>No conversations here.</p>}
      <ul>
        {data?.map((c) => (
          <li key={c.id}>
            <button type="button" className="row" onClick={() => onOpen(c.id)}>
              <strong>{nameOf(c)}</strong> <span>{STATUS[c.status]}</span> {c.unread > 0 && <em>{c.unread} new</em>}{" "}
              {c.assignee && <span>{c.assignee.name}</span>} <span className="preview">{c.last_text}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Thread({ id, onBack, userId, canReply, canAssign }: Props & { id: string; onBack: () => void }) {
  const [limit, setLimit] = useState(100);
  const fetcher = useCallback(() => api.conversation(id, limit), [id, limit]);
  const { data, problem, reload } = usePolled<ConversationDetail>(fetcher);
  const [refused, setRefused] = useState("");
  const [staff, setStaff] = useState<Staff[]>([]);

  useEffect(() => {
    if (canAssign) api.staff().then(setStaff, (error: Error) => setRefused(error.message));
  }, [canAssign]);

  const unread = data?.unread ?? 0;
  useEffect(() => {
    // Only tidies the counter, so a failure is not worth telling anyone about.
    if (unread > 0 && canReply) api.markRead(id).catch(() => undefined);
  }, [id, unread, canReply]);

  async function run(action: () => Promise<unknown>) {
    setRefused("");
    try {
      await action();
    } catch (error) {
      setRefused((error as Error).message);
    }
    reload();
  }

  const back = (
    <button type="button" onClick={onBack}>
      Back to the list
    </button>
  );
  if (!data)
    return (
      <section aria-label="Conversation">
        {back}
        {problem && <p role="alert">{problem}</p>}
      </section>
    );

  const customer = nameOf(data);
  const finished = data.status === "resolved" || data.status === "closed";
  const held = data.status === "human_required" || data.status === "human_active";
  const other = data.assignee !== null && data.assignee.id !== userId;
  const canAct = canReply && !finished && (!other || canAssign);

  return (
    <section aria-label="Conversation">
      {back}
      <h2>{customer}</h2>
      <p>
        {data.contact.phone_e164} · {STATUS[data.status]}
      </p>
      {held && data.handoff_reason && (
        <p>Handed over: {REASONS[data.handoff_reason] ?? "the assistant could not answer"}</p>
      )}
      {other && !finished && <p>{data.assignee?.name} is handling this conversation.</p>}
      {(refused || problem) && <p role="alert">{refused || problem}</p>}

      {canAct && (
        <p className="actions">
          {canAssign ? (
            <label>
              Assigned to
              <select
                value={data.assignee?.id ?? ""}
                onChange={(event) => run(() => api.assign(id, event.target.value || null))}
              >
                <option value="">Nobody</option>
                {staff.map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.name}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <button type="button" onClick={() => run(() => api.assign(id, data.assignee ? null : userId))}>
              {data.assignee ? "Release" : "Assign to me"}
            </button>
          )}
          {held ? (
            <button type="button" onClick={() => run(() => api.resumeAssistant(id))}>
              Hand back to assistant
            </button>
          ) : (
            <button type="button" onClick={() => run(() => api.takeOver(id))}>
              Take over
            </button>
          )}
          <button type="button" onClick={() => run(() => api.resolve(id))}>
            Resolve
          </button>
        </p>
      )}

      {data.total_messages > data.messages.length && limit < MOST_MESSAGES && (
        <button type="button" onClick={() => setLimit(limit + 100)}>
          Show earlier messages
        </button>
      )}
      <ul>
        {data.messages.map((m) => (
          <li key={m.id} className={`message ${m.direction}`}>
            <small>
              {sender(m, customer)} · {when(m.created_at)}
            </small>
            <p>{m.text_body ?? `(${m.message_type})`}</p>
            {m.provider_status === "failed" && <small role="alert">Not sent ({m.error_code})</small>}
            {(m.provider_status === "queued" || m.provider_status === "sending") && <small>Sending…</small>}
          </li>
        ))}
      </ul>

      {canReply && !other && data.reply_blocked && <p>{BLOCKED[data.reply_blocked] ?? data.reply_blocked}</p>}
      {canReply && !other && !data.reply_blocked && (
        <Form
          submit="Send"
          resetOnDone
          action={async (values) => {
            await api.reply(id, values.text);
            reload();
          }}
        >
          <label>
            Your reply
            <textarea name="text" rows={3} maxLength={4096} required />
          </label>
        </Form>
      )}

      <section aria-label="Notes">
        <h3>Notes</h3>
        <ul>
          {data.notes.map((note) => (
            <li key={note.id} className="message">
              <small>
                {note.author ?? "Someone who left"} · {when(note.created_at)}
              </small>
              <p>{note.body}</p>
            </li>
          ))}
        </ul>
        {canReply && (
          <Form
            submit="Add note"
            resetOnDone
            action={async (values) => {
              await api.addNote(id, values.body);
              reload();
            }}
          >
            <label>
              Note for your team
              <textarea name="body" rows={2} maxLength={2000} required />
            </label>
          </Form>
        )}
      </section>
    </section>
  );
}
