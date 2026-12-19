import { useCallback, useEffect, useState } from "react";
import { api, type UnansweredQuestion } from "../services/api";

export function Unanswered({ canManage }: { canManage: boolean }) {
  const [items, setItems] = useState<UnansweredQuestion[] | null>(null);
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    try {
      setItems(await api.unanswered());
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function dismiss(question: string) {
    setProblem("");
    try {
      await api.dismissQuestion(question);
      await load();
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  return (
    <section aria-label="Questions it couldn't answer">
      <h2>Questions it couldn't answer</h2>
      <p>Add the answers to your documents, then dismiss the question.</p>
      {problem && <p role="alert">{problem}</p>}
      {items?.length === 0 && <p>Nothing so far.</p>}
      <ul>
        {items?.map((item) => (
          <li key={item.question}>
            <span>{item.question}</span>{" "}
            <small>
              asked {item.times} {item.times === 1 ? "time" : "times"}, last{" "}
              {new Date(item.last_asked).toLocaleDateString()}
            </small>{" "}
            {canManage && (
              <button type="button" onClick={() => dismiss(item.question)}>
                Dismiss
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
