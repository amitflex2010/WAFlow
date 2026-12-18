import { useEffect, useState } from "react";

async function apiStatus(): Promise<string> {
  try {
    const response = await fetch("/health/ready");
    // A proxy error page is not JSON, and lands in the catch.
    const checks: Record<string, boolean> = await response.json();
    const failed = Object.keys(checks).filter((name) => !checks[name]);
    return failed.length ? `API not ready: ${failed.join(", ")}` : "API ready";
  } catch {
    return "API unreachable";
  }
}

export function App() {
  const [status, setStatus] = useState("Checking the API…");

  useEffect(() => {
    void apiStatus().then(setStatus);
  }, []);

  return (
    <main>
      <h1>WAFlow AI</h1>
      <p role="status">{status}</p>
    </main>
  );
}
