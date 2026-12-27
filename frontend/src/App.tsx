import { useCallback, useEffect, useState } from "react";
import { AuthPanel } from "./features/auth/AuthPanel";
import { CartPanel } from "./features/cart/CartPanel";
import { ChatPanel } from "./features/chat/ChatPanel";
import { getProfile } from "./lib/api";
import type { Profile } from "./lib/types";

const TOKEN_STORAGE_KEY = "twiggy_token";

export default function App() {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY)
  );
  const [profile, setProfile] = useState<Profile | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const [copiedToken, setCopiedToken] = useState(false);

  useEffect(() => {
    if (!token) return;
    let active = true;
    getProfile(token)
      .then((prof) => {
        if (active) setProfile(prof);
      })
      .catch(() => {
        if (active) {
          localStorage.removeItem(TOKEN_STORAGE_KEY);
          setToken(null);
          setProfile(null);
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleAuthenticated = useCallback((newToken: string, newProfile: Profile) => {
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    setToken(newToken);
    setProfile(newProfile);
  }, []);

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setProfile(null);
  };

  const handleCopyToken = async () => {
    if (!token) return;
    await navigator.clipboard.writeText(token);
    setCopiedToken(true);
    setTimeout(() => setCopiedToken(false), 2000);
  };

  if (!token) {
    return <AuthPanel onAuthenticated={handleAuthenticated} />;
  }

  if (!profile) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-sm text-slate-300">
        Restoring your session...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="text-sm font-bold tracking-wide text-emerald-400">
            TWIGGY GENIE
          </span>
          <span className="text-xs text-slate-400">
            {profile.city} · {profile.diet} · budget ₹{profile.default_budget}
            {profile.allergens.length > 0
              ? ` · no ${profile.allergens.join(", ")}`
              : ""}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopyToken()}
            title="Copy bearer token for /mcp (Claude Desktop / MCP Inspector)"
            className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20"
          >
            {copiedToken ? "Copied MCP Token ✓" : "Copy MCP Token"}
          </button>
          <button
            type="button"
            onClick={handleLogout}
            className="rounded-lg border border-slate-700 px-3 py-1 text-xs text-slate-300 hover:border-slate-500"
          >
            Sign out ({profile.name})
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-7xl p-4 grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2">
          <ChatPanel
            token={token}
            onCartOrOrderChanged={() => setRefreshTick((n) => n + 1)}
          />
        </div>
        <CartPanel token={token} refreshTick={refreshTick} />
      </main>
    </div>
  );
}
