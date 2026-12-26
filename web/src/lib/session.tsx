import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { ApiError, loadSession, mint, RENEWED, request, saveSession, type Session } from "./api";
import { newClient } from "./query";

export type Me = { id: string; name: string; org_id: string | null; permissions: string[] };
type State = { me: Me | null; ready: boolean; error: unknown; signIn: (by: string | Promise<Session>) => Promise<void>; signOut: () => void; expire: (why: unknown) => void; left: boolean };
// signIn: mã một tài khoản mô phỏng, hoặc phiên đang được Cognito cấp
// left: vừa tự đăng xuất, nên lần đăng nhập sau không quay lại trang cũ. expire: phiên bị API từ chối, giữ lý do để trang đăng nhập nói ra

const Ctx = createContext<State | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [left, setLeft] = useState(false);
  const [client] = useState(newClient);
  const turn = useRef(0);          // lần đăng nhập mới nhất: phản hồi đến muộn của lần trước thì bỏ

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

  const signIn = useCallback(async (by: string | Promise<Session>) => {
    const mine = ++turn.current;
    const late = () => turn.current !== mine;
    let next: Me;
    try {
      const s = await (typeof by === "string" ? mint(by) : by);
      if (late()) return;
      saveSession(s);
      next = await request<Me>("/me");
    } catch (e) {
      if (late()) return;
      saveSession(null);          // không để lại token của lần đăng nhập hỏng
      throw e instanceof ApiError && e.status === 404 ? new ApiError(401, "user_disabled") : e;
    }
    if (late()) return;
    client.clear();
    setError(null);
    setLeft(false);
    setMe(next);
  }, [client]);
  const close = useCallback((why: unknown, byChoice: boolean) => {
    turn.current++;
    saveSession(null);
    client.clear();
    setError(why);
    setLeft(byChoice);
    setMe(null);
  }, [client]);
  const signOut = useCallback(() => {
    const leave = loadSession()?.leave;
    close(null, true);
    if (leave) location.assign(leave);
  }, [close]);
  const expire = useCallback((why: unknown) => close(why, false), [close]);
  return <Ctx.Provider value={{ me, ready, error, signIn, signOut, expire, left }}><QueryClientProvider client={client}>{children}</QueryClientProvider></Ctx.Provider>;
}

export function useSession() {
  const s = useContext(Ctx);
  if (!s) throw new Error("thiếu SessionProvider");
  return s;
}
