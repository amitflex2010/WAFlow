import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api, type KnowledgeDocument } from "../services/api";
import { Icon } from "./Icon";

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
  const [picked, setPicked] = useState<File | null>(null);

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
    if (!picked) {
      setProblem("Choose a file first.");
      return;
    }
    void run(async () => {
      await api.uploadDocument(picked);
      form.reset();
      setPicked(null);
    });
  }

  return (
    <section aria-label="Documents">
      <h2>Documents</h2>
      <p>The assistant answers from these.</p>
      {problem && <p role="alert">{problem}</p>}
      {canManage && (
        <form className="upload" onSubmit={upload}>
          <label
            className="drop"
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              setPicked(event.dataTransfer.files[0] ?? null);
            }}
          >
            <Icon name="upload" />
            <strong>{picked ? picked.name : "Drop a file here, or click to choose"}</strong>
            <small>PDF, Word, text or CSV, up to 10 MB</small>
            <input
              type="file"
              name="file"
              aria-label="Choose a file"
              accept=".pdf,.docx,.txt,.md,.csv"
              onChange={(event) => setPicked(event.target.files?.[0] ?? null)}
            />
          </label>
          <button type="submit" disabled={busy}>
            <Icon name="upload" />
            Upload
          </button>
        </form>
      )}
      <ul>
        {documents.map((document) => (
          <li key={document.id}>
            <Icon name="doc" />
            <span className="grow">{document.filename}</span>{" "}
            <span className="pill" data-state={document.status}>
              {status(document)}
            </span>
            {canManage && (
              <>
                {document.status === "failed" && (
                  <button
                    type="button"
                    aria-label={`Index ${document.filename} again`}
                    onClick={() => run(() => api.reindexDocument(document.id))}
                  >
                    <Icon name="retry" />
                    Index again
                  </button>
                )}
                <button
                  type="button"
                  className="danger"
                  aria-label={`Delete ${document.filename}`}
                  onClick={() => run(() => api.deleteDocument(document.id))}
                >
                  <Icon name="trash" />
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
