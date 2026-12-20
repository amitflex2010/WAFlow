import { useEffect, useState } from "react";
import { api, type WhatsAppAccount } from "../services/api";
import { WhatsAppStatus } from "./Icon";

const STATES: Record<string, string> = {
  token_invalid: "Meta rejected the access token. Ask the platform operator to reconnect the number.",
};

export function Connection() {
  const [accounts, setAccounts] = useState<WhatsAppAccount[] | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    api.whatsappAccounts().then(setAccounts, (error: Error) => setProblem(error.message));
  }, []);

  const live = accounts?.filter((a) => a.connection_status !== "disconnected");
  return (
    <section aria-label="WhatsApp">
      <h2>WhatsApp</h2>
      {problem && <p role="alert">{problem}</p>}
      {live?.length === 0 && <p>No number is connected yet.</p>}
      <ul>
        {live?.map((account) => (
          <li key={account.id}>
            <WhatsAppStatus status={account.connection_status} />
            <span>{account.display_phone_number}</span>
            {account.connection_status !== "connected" && (
              <span role="alert">{STATES[account.connection_status] ?? account.connection_status}</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
