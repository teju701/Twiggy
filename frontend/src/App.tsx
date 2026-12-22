import { useEffect, useState } from "react";

interface HealthResponse {
  status: string;
}

export default function App() {
  const [health, setHealth] = useState<string>("checking...");

  useEffect(() => {
    let active = true;
    fetch("/health")
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        const data = (await res.json()) as HealthResponse;
        if (active) {
          setHealth(data.status);
        }
      })
      .catch(() => {
        if (active) {
          setHealth("unreachable");
        }
      });

    return () => {
      active = false;
    };
  }, []);

  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <div className="max-w-lg w-full rounded-2xl border border-slate-800 bg-slate-900/80 p-8 shadow-xl">
        <p className="text-xs font-semibold uppercase tracking-widest text-emerald-400">
          Twiggy Genie
        </p>
        <h1 className="mt-2 text-2xl font-bold text-white">
          The LLM proposes, the code disposes.
        </h1>
        <p className="mt-2 text-sm text-slate-300">
          Policy-enforced food ordering over MCP and Genie web chat.
        </p>
        <div className="mt-6 flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 px-4 py-3 text-sm">
          <span className="text-slate-400">Backend /health</span>
          <span className="font-mono font-semibold text-emerald-400">{health}</span>
        </div>
      </div>
    </main>
  );
}
