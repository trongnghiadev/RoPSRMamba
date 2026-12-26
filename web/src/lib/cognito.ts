import { ApiError, exchange, type Session } from "./api";

/** Đăng nhập ở trang của Cognito (authorization code + PKCE): trang web này không bao giờ thấy mật khẩu. */
export type Cognito = { client_id: string; domain: string };

const KEY = "rop.sign-in";          // giữ tới lúc quay lại; dùng đúng một lần
const back = () => `${location.origin}/sign-in/`;
const text = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const random = () => text(crypto.getRandomValues(new Uint8Array(32)));

/** Địa chỉ trang đăng nhập của Cognito. `wanted`: trang định mở, nhớ lại để quay về sau khi đăng nhập. */
export async function start(c: Cognito, wanted?: string) {
  const verifier = random(), state = random();
  const challenge = text(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
  sessionStorage.setItem(KEY, JSON.stringify({ verifier, state, wanted }));
  return `${c.domain}/oauth2/authorize?${new URLSearchParams({ response_type: "code", client_id: c.client_id, redirect_uri: back(), scope: "openid", state, code_challenge: challenge, code_challenge_method: "S256" })}`;
}

/** Đăng xuất phải qua Cognito, không thì lần sau bấm Đăng nhập là vào thẳng bằng tài khoản cũ. */
export const leaving = (c: Cognito) => `${c.domain}/logout?${new URLSearchParams({ client_id: c.client_id, logout_uri: back() })}`;

export type Answer = { code?: string; state?: string; error?: string };
type Pending = { verifier: string; wanted?: string };

/** Lấy ra phần đã nhớ lúc đi, và xóa luôn. Không khớp `state` thì đây không phải lần đăng nhập do trang này mở: bỏ. */
export function take(state?: string): Pending | null {
  try {
    const p = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
    return p && state && p.state === state ? p : null;
  } catch {
    return null;
  } finally {
    sessionStorage.removeItem(KEY);
  }
}

/** Đổi mã một lần của Cognito lấy ID token, rồi đổi ID token lấy phiên của API. Access token và refresh token không giữ lại. */
export async function finish(c: Cognito, answer: Answer, pending: Pending | null): Promise<Session> {
  if (!answer.code || !pending) throw new ApiError(401, "sign_in_interrupted");
  const body = new URLSearchParams({ grant_type: "authorization_code", client_id: c.client_id, code: answer.code, redirect_uri: back(), code_verifier: pending.verifier });
  const r = await fetch(`${c.domain}/oauth2/token`, { method: "POST", body, cache: "no-store" }).catch(() => { throw new ApiError(0, "network"); });
  const got = await r.json().catch(() => null);
  if (!r.ok || typeof got?.id_token !== "string") throw new ApiError(401, "sign_in_interrupted");
  return { ...(await exchange(got.id_token)), leave: leaving(c) };
}
