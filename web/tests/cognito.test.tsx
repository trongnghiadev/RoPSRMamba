import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { createHash } from "node:crypto";
import axe from "axe-core";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import "@/features/home";
import "@/features/sign-in";
import { loadSession, request, saveSession } from "@/lib/api";
import { finish, leaving, start, take, type Cognito } from "@/lib/cognito";
import { renderApp } from "./app";

const C: Cognito = { client_id: "c1", domain: "https://rop.auth.test" };
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
type Call = [string, RequestInit | undefined];

/** API và Cognito giả; `over` đổi câu trả lời của từng địa chỉ. */
function serve(over: Record<string, () => Response> = {}) {
  const f = vi.fn(async (...[url]: Call) => {
    const own = Object.keys(over).find((k) => url.endsWith(k));
    if (own) return over[own]();
    if (url === "/api/auth/config") return reply({ mode: "cognito", ...C });
    if (url === `${C.domain}/oauth2/token`) return reply({ id_token: "ID", access_token: "ACCESS", refresh_token: "REFRESH" });
    if (url === "/api/auth/token") return reply({ token: "T", user_id: "u1", expires_in: 900 });
    if (url === "/api/me") return reply({ id: "u1", name: "Nguyễn Văn An", org_id: "o", permissions: ["ORG_STATS_VIEW"] });
    return reply({ detail: "not_found" }, 404);
  });
  vi.stubGlobal("fetch", f);
  return f;
}

/** jsdom không chuyển trang được: ghi lại địa chỉ định tới. */
function watchLeaving() {
  const went: string[] = [], real = window.location;
  vi.stubGlobal("location", new Proxy({} as Location, { get: (_, k) => { if (k === "assign") return (u: string) => { went.push(u); }; const v = Reflect.get(real, k); return typeof v === "function" ? v.bind(real) : v; } }));
  return went;
}

const at = (path: string) => history.replaceState(null, "", path);

beforeEach(() => { sessionStorage.clear(); at("/sign-in/"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test("địa chỉ sang Cognito: PKCE S256, state mới mỗi lần, không lộ verifier", async () => {
  const a = new URL(await start(C, "/live/")), kept = JSON.parse(sessionStorage.getItem("rop.sign-in")!), q = a.searchParams;
  expect(a.origin + a.pathname).toBe("https://rop.auth.test/oauth2/authorize");
  expect([q.get("response_type"), q.get("client_id"), q.get("scope"), q.get("code_challenge_method"), q.get("redirect_uri")]).toEqual(["code", "c1", "openid", "S256", `${location.origin}/sign-in/`]);
  expect(q.get("code_challenge")).toBe(createHash("sha256").update(kept.verifier).digest("base64url"));
  expect(kept.verifier).toMatch(/^[\w-]{43}$/);
  expect(a.href).not.toContain(kept.verifier);
  expect(new URL(await start(C)).searchParams.get("state")).not.toBe(q.get("state"));
});

test("state sai, thiếu, hoặc dùng lại đều bị bỏ, và không gọi Cognito", async () => {
  const f = serve();
  for (const bad of ["khac", undefined, ""]) {
    await start(C);
    expect(take(bad)).toBeNull();
    expect(sessionStorage.length).toBe(0);
  }
  const state = new URL(await start(C)).searchParams.get("state")!;
  expect(take(state)).toBeTruthy();
  expect(take(state)).toBeNull();
  await expect(finish(C, { code: "x", state }, null)).rejects.toMatchObject({ code: "sign_in_interrupted" });
  expect(f).not.toHaveBeenCalled();
});

test("bấm Đăng nhập thì sang Cognito; trang không có ô mật khẩu", async () => {
  serve();
  const went = watchLeaving();
  at("/sign-in/?redirect=%2Flive%2F");
  renderApp();
  fireEvent.click(await screen.findByRole("button", { name: "Đăng nhập" }));
  await waitFor(() => expect(went).toHaveLength(1));
  expect(went[0]).toContain("https://rop.auth.test/oauth2/authorize?");
  expect(JSON.parse(sessionStorage.getItem("rop.sign-in")!).wanted).toBe("/live/");
  expect(document.querySelectorAll("input, select")).toHaveLength(0);
  expect(screen.getByText("Đăng nhập xong sẽ mở trang Phát lại trực tiếp.")).toBeTruthy();
  expect((await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } })).violations).toEqual([]);
});

test("quay về từ Cognito: vào được, chỉ giữ ID token, mã không còn trên địa chỉ", async () => {
  const f = serve();
  const { searchParams: q } = new URL(await start(C)), { verifier } = JSON.parse(sessionStorage.getItem("rop.sign-in")!);
  at(`/sign-in/?code=MA&state=${q.get("state")}`);
  renderApp();
  await screen.findByRole("heading", { name: "Xin chào Nguyễn Văn An" });
  const swaps = f.mock.calls.filter(([u]) => u.endsWith("/oauth2/token"));
  expect(swaps).toHaveLength(1);
  expect(Object.fromEntries(swaps[0][1]!.body as URLSearchParams)).toEqual({ grant_type: "authorization_code", client_id: "c1", code: "MA", redirect_uri: `${location.origin}/sign-in/`, code_verifier: verifier });
  expect(new Headers(f.mock.calls.find(([u]) => u === "/api/auth/token")![1]!.headers).get("Authorization")).toBe("Bearer ID");
  expect(loadSession()).toEqual({ userId: "u1", token: "T", idToken: "ID", leave: leaving(C) });
  expect(JSON.stringify({ ...sessionStorage })).not.toMatch(/ACCESS|REFRESH/);
  expect(location.pathname + location.search).toBe("/");
});

test.each([
  ["Cognito báo lỗi", "?error=access_denied", {}, /chưa xong/],
  ["mã hết hạn", "?code=MA", { "/oauth2/token": () => reply({ error: "invalid_grant" }, 400) }, /chưa xong/],
  ["tài khoản bị khóa", "?code=MA", { "/auth/token": () => reply({ detail: "user_disabled" }, 401) }, /đã bị khóa/],
])("%s: ở lại trang, nói lý do, đổi được tài khoản", async (_, query, over, why) => {
  serve(over);
  const went = watchLeaving();
  const state = new URL(await start(C)).searchParams.get("state");
  at(`/sign-in/${query}&state=${state}`);
  renderApp();
  expect((await screen.findByRole("alert")).textContent).toMatch(why);
  expect([location.pathname, location.search, sessionStorage.length]).toEqual(["/sign-in/", "", 0]);
  fireEvent.click(await screen.findByRole("button", { name: "Dùng tài khoản khác" }));
  expect(went).toEqual([leaving(C)]);
});

test("token của API hết hạn: xin lại bằng ID token, giữ nguyên phần còn lại của phiên", async () => {
  saveSession({ userId: "u1", token: "old", idToken: "ID", leave: "L" });
  let first = true;
  const f = serve({ "/x": () => { const r = first ? reply({ detail: "invalid_token" }, 401) : reply({ ok: 1 }); first = false; return r; } });
  expect(await request("/x")).toEqual({ ok: 1 });
  expect(loadSession()).toEqual({ userId: "u1", token: "T", idToken: "ID", leave: "L" });
  expect(f.mock.calls.some(([u]) => u.includes("/dev/login"))).toBe(false);
});

test("ID token cũng hết hạn: báo hết phiên", async () => {
  saveSession({ userId: "u1", token: "old", idToken: "ID" });
  serve({ "/x": () => reply({ detail: "invalid_token" }, 401), "/auth/token": () => reply({ message: "Unauthorized" }, 401) });
  await expect(request("/x")).rejects.toMatchObject({ status: 401, code: "session_expired" });
});

test("đăng xuất thì đăng xuất cả ở Cognito", async () => {
  serve();
  const went = watchLeaving();
  saveSession({ userId: "u1", token: "T", idToken: "ID", leave: leaving(C) });
  at("/");
  renderApp();
  await screen.findByRole("heading", { name: "Xin chào Nguyễn Văn An" });
  fireEvent.keyDown(screen.getByRole("button", { name: /Nguyễn Văn An/ }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name: "Đăng xuất" }));
  expect(went).toEqual([leaving(C)]);
  expect(loadSession()).toBeNull();
});
