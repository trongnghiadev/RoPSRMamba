import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { ApiError, loadSession, login, RENEWED, request, saveSession } from "./api";
import { newClient } from "./query";

export type Me = { id: string; org_id: string | null; permissions: string[] };
type State = { me: Me | null; ready: boolean; error: unknown; signIn: (id: string) => Promise<void>; signOut: () => void };

const Ctx = createContext<State | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [client] = useState(newClient);

  useEffect(() => {
    if (!loadSession()) return setReady(true);
    request<Me>("/me")
      .then(setMe)
      .catch((e) => {
        if (e instanceof ApiError && (e.status === 401 || e.status === 404)) saveSession(null);
        setError(e);
      })
      .finally(() => setReady(true));
  }, []);

  useEffect(() => {
    const again = () => { request<Me>("/me").then((m) => { if (loadSession()?.userId === m.id) setMe(m); }).catch(() => {}); };
    addEventListener(RENEWED, again);
    return () => removeEventListener(RENEWED, again);
  }, []);

  const signIn = useCallback(async (id: string) => {
    await login(id);
    setMe(await request<Me>("/me"));
    setError(null);
  }, []);
  const signOut = useCallback(() => {
    saveSession(null);
    client.clear();
    setMe(null);
  }, [client]);
  return <Ctx.Provider value={{ me, ready, error, signIn, signOut }}><QueryClientProvider client={client}>{children}</QueryClientProvider></Ctx.Provider>;
}

export function useSession() {
  const s = useContext(Ctx);
  if (!s) throw new Error("thiếu SessionProvider");
  return s;
}
