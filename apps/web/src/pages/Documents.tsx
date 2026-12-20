import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api, type KnowledgeDocument } from "../services/api";

const POLL_MS = 3000;

function status(document: KnowledgeDocument) {
  if (document.status === "processing") return "Reading…";
  if (document.status === "ready") return "Ready";
  return `Failed: ${document.error_message}`;
}

export function Documents({ canManage }: { canManage: boolean }) {
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setDocuments(await api.documents());
  }, []);

  useEffect(() => {
    load().catch((error: Error) => setProblem(error.message));
  }, [load]);

  // Ask again while anything is still being read. A new list restarts the timer.
  useEffect(() => {
    if (!documents.some((d) => d.status === "processing")) return;
    const timer = setTimeout(() => {
      load().catch((error: Error) => setProblem(error.message));
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [documents, load]);

  async function run(action: () => Promise<unknown>) {
    setProblem("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setProblem((error as Error).message);
    }
    await load().catch((error: Error) => setProblem(error.message));
    setBusy(false);
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = (form.elements.namedItem("file") as HTMLInputElement).files?.[0];
    if (!file) {
      setProblem("Choose a file first.");
      return;
    }
    void run(async () => {
      await api.uploadDocument(file);
      form.reset();
    });
  }

  return (
    <section aria-label="Documents">
      <h2>Documents</h2>
      <p>The assistant answers from these. PDF, Word, text or CSV, up to 10 MB each.</p>
      {problem && <p role="alert">{problem}</p>}
      {canManage && (
        <form onSubmit={upload}>
          <label>
            Choose a file
            <input type="file" name="file" accept=".pdf,.docx,.txt,.md,.csv" />
          </label>
          <button type="submit" disabled={busy}>
            Upload
          </button>
        </form>
      )}
      <ul>
        {documents.map((document) => (
          <li key={document.id}>
            <span>{document.filename}</span> <span>{status(document)}</span>
            {canManage && (
              <>
                {document.status === "failed" && (
                  <button
                    type="button"
                    aria-label={`Index ${document.filename} again`}
                    onClick={() => run(() => api.reindexDocument(document.id))}
                  >
                    Index again
                  </button>
                )}
                <button
                  type="button"
                  className="danger"
                  aria-label={`Delete ${document.filename}`}
                  onClick={() => run(() => api.deleteDocument(document.id))}
                >
                  Delete
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
