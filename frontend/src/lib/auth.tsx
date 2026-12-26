import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, onUnauthorized } from "../api";
import type { SessionUser } from "../types";
import { useAppStore } from "../store/appStore";
import { endUserSession } from "./session";
import { LoginScreen } from "../features/auth/LoginScreen.tsx";

interface AuthContextValue {
  user: SessionUser;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth() called outside AuthGate");
  return ctx;
}

/**
 * Gates the whole app behind a login/first-run-setup screen. Renders
 * children (the real app) only once a valid session exists, and registers
 * the api layer's global 401 handler so a session expiring mid-use bounces
 * back here too, not just on initial load.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SessionUser | null | undefined>(undefined); // undefined = still checking
  const [needsSetup, setNeedsSetup] = useState(false);
  const queryClient = useQueryClient();

  // Ending a session drops ALL cached server state: the query cache (summary,
  // accounts, profile, games, the family-activity feed) and the transient
  // sync progress were fetched under the previous user and must not leak to
  // whoever logs in next on the same tab.
  const endSession = useCallback(() => {
    setUser(null);
    // bump FIRST: any async continuation still in flight (a sync poll, a
    // syncAll request) compares its captured generation against the new one
    // and drops its write instead of recreating cleared state.
    endUserSession();
    queryClient.clear();
    useAppStore.getState().setProgress(null);
  }, [queryClient]);

  const check = useCallback(() => {
    api.authStatus()
      .then((s) => {
        setUser(s.user);
        setNeedsSetup(s.needs_setup);
      })
      .catch(() => {
        setUser(null);
        setNeedsSetup(false);
      });
  }, []);

  useEffect(() => {
    check();
    onUnauthorized(endSession);
  }, [check, endSession]);

  async function logout() {
    await api.logout().catch(() => {});
    endSession();
  }

  if (user === undefined) {
    return <div className="flex min-h-screen items-center justify-center text-muted">Loading…</div>;
  }
  if (!user) {
    return <LoginScreen needsSetup={needsSetup} onAuthenticated={check} />;
  }
  return <AuthContext.Provider value={{ user, logout }}>{children}</AuthContext.Provider>;
}
