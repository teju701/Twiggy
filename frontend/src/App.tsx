import { useCallback, useEffect, useState } from "react";
import { AuthPanel } from "./features/auth/AuthPanel";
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

  if (!token || !profile) {
    return <AuthPanel onAuthenticated={handleAuthenticated} />;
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
        <button
          type="button"
          onClick={handleLogout}
          className="rounded-lg border border-slate-700 px-3 py-1 text-xs text-slate-300 hover:border-slate-500"
        >
          Sign out ({profile.name})
        </button>
      </header>

      <main className="mx-auto max-w-7xl p-4 grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2">
          <ChatPanel
            token={token}
            onCartOrOrderChanged={() => setRefreshTick((n) => n + 1)}
          />
        </div>
        <aside className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 text-sm text-slate-300">
          <h2 className="font-semibold text-white">Cart &amp; Live Orders</h2>
          <p className="mt-2 text-xs text-slate-400">
            Live cart panel with safety receipt and SSE order tracker coming in
            Feature 14 (updates: {refreshTick}).
          </p>
        </aside>
      </main>
    </div>
  );
}
