import axe from "axe-core";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import "@/features/admin/Audit";
import "@/features/admin/Data";
import "@/features/admin/Jobs";
import "@/features/admin/Models";
import "@/features/admin/Orgs";
import "@/features/admin/Pipeline";
import "@/features/admin/Security";
import "@/features/admin/System";
import "@/features/admin/Users";
import "@/features/drift";
import "@/features/explore";
import "@/features/home";
import "@/features/sign-in";
import "@/features/image";
import "@/features/live";
import "@/features/shared";
import "@/features/timeline";
import "@/features/upload";
import { saveSession } from "@/lib/api";
import { SessionProvider, useSession } from "@/lib/session";
import { IMAGE_PAGE, PAGES } from "@/lib/pages";
import { ADMIN_API, ADMIN_PERMISSIONS } from "./admin-data";
import { renderApp } from "./app";

const ALL = ["IMAGE_VIEW", "ORG_STATS_VIEW", "CASE_READ", "RESULT_VIEW", "COMPARE_VIEW", "CROSS_ORG_AGGREGATE", "IMAGE_UPLOAD", ...ADMIN_PERMISSIONS];
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const row = { minute: 1.7e9, queued: 5, done: 4, failed: 1, rop: 1, low_confidence: 0, drift: 1 };
const label = { rop: true, max_stage: 2, aggressive_rop: null, plus_status: "plus", treated: null };
const visit = (id: string, l: object, images: object[]) => ({ case_id: id, case_code: id, device: null, exam_date: "2020-01-01T00:00:00", exam_date_simulated: true, pma_weeks: 30, pma_simulated: true, label: l,
  prediction: { rop: true, images: 1, images_rop: 1, simulated: true }, images });
const one = { image_id: "i1", eye: null, rop_binary: 1, rop_stage: 2, pred: "no_rop", confidence: 0.9, low_confidence: true };
const shot = (id: string, o = {}) => ({ image_id: id, source: "s", device: null, eye: "OD", width: 640, height: 480, split: "train", status: "ingested", exclude_reason: null, label: { rop_binary: 1, rop_stage: 2, aggressive_rop: null, plus_status: null, treated: null },
  qc_flags: ["too_dark"], near: 1, exact: 0, thumb: "/files/a.png", ...o });
const API: Record<string, unknown> = {
  "/orgs/o/images/summary": { used: 60, excluded: 1, unknown: 2, groups: 1 },
  "/orgs/o/images": { summary: { used: 60, excluded: 1, unknown: 2, groups: 1 }, page: 0, page_size: 24, total: 60, rows: [shot("i1"), shot("i3", { status: "excluded", exclude_reason: "x", split: null })],
    facets: { label: { rop: 3, no_rop: 2 }, split: { train: 4, none: 1 }, flag: { none: 1, too_dark: 2 }, dup: { near: 2, exact: 0 }, device: { none: 5 }, source: { s: 5 }, status: { ingested: 60, excluded: 1 } } },
  "/orgs/o/duplicates": { page: 0, page_size: 10, total: 2, differ: { label: 1, split: 0, eye: 0, patient: 0 }, compared: { label: 2, split: 2, eye: 0, patient: 1 }, groups: [{ differ: ["label"], unknown: ["eye"], images: [shot("i1"), shot("i2")] }, { differ: [], unknown: ["eye", "patient"], images: [shot("i4"), shot("i5")] }] },
  ...ADMIN_API,
  "/auth/config": { mode: "dev" },
  "/dev/users": [{ id: "u1", name: "Nguyễn Văn An", org_id: "o", roles: ["doctor"], permissions: ALL }],
  "/orgs/o/live": { minutes: Array.from({ length: 15 }, (_, i) => ({ ...row, minute: row.minute + 60 * i })), total: row, waiting: 1, latency_s: { p50: 3, p95: 8, over_max: 0 }, drift_now: true, drift_watched: true, cost_usd_estimate: 0.01 },
  "/orgs/o/drift": { watched: true, window: 100, consecutive: 2, images: 3, since: 1.7e9, last: 1.7e9, closed: 3, alert: ["resolution"],
    features: { brightness: { edges: [10, 20], counts: [5, 5, 5], threshold: 0.5 }, resolution: { names: ["640x480", "khác"], counts: [9, 0], threshold: 0.2 } },
    windows: [0.1, 5, 6].map((p, i) => ({ from: 1.7e9, to: 1.7e9 + 60, psi: { brightness: i === 1 ? null : 0.1, resolution: p }, alert: i === 2 ? ["resolution"] : [], counts: { brightness: i === 1 ? [0, 0, 0] : [30, 30, 40], resolution: [i ? 0 : 100, i ? 100 : 0] } })) },
  "/orgs/o/patients": [{ case_id: "a", visits: 2, ga_weeks: 27 }],
  "/cases/a/timeline": { patient_known: true, ga_weeks: 27, axis: "pma", eye_known: false, model_version: "m:1", events: [{ type: "first_rop", case_id: "a" }],
    visits: [visit("a", label, [one]), visit("b", { ...label, rop: null, max_stage: null, plus_status: null }, [{ ...one, image_id: "i2", rop_binary: null, rop_stage: null, pred: null, confidence: null }])],
    warnings: [{ type: "x", from_case_id: "a", to_case_id: "b", simulated: true }] },
  "/stats/shared/": { template: "rop_rate_by_ga_bw", month: "2026-04", epsilon: 0.5, orgs_included: ["o", "p", "q"], k_min: 5, shown_from: 13, count_margin_95: 6, charged: true, epsilon_remaining: 0,
    cells: [{ ga_weeks: "< 28", birth_weight_g: "< 1000", hidden: false, patients: 40, rop_rate: 0.5, rate_margin_95: 0.1 }, { ga_weeks: "< 28", birth_weight_g: "≥ 1000", hidden: true }] },
  "/stats/shared": { epsilon_remaining: 0.5, epsilon_budget: 2, templates: [{ id: "rop_rate_by_ga_bw", title: "Theo tuổi thai", epsilon: 0.5, needs_year: true, note: "Lưu ý" }] },
  "/images/i1/similar": { backbone_version: "b", simulated: true, results: [{ image_id: "i2", score: 0.9, source: "s", device: null, label: { rop_binary: null, rop_stage: null }, same_patient: null, duplicate: false, thumb: "/files/b.png" }] },
  "/images/i1/lineage": { complete: false, problems: ["simulated_prediction"], prediction: { id: "p" }, model: null, data_version: null, image: { sha256: "ab", source: "s", ingested_at: null, in_training_set: null } },
  "/images/i1/prediction": { model_version: "m:1", pred: "rop", confidence: 0.9, probs: { ensemble: 0.9 }, threshold: 0.5, calibrated: false, simulated: true },
  "/images/i1": { image_id: "i1", source: "s", device: null, eye: null, width: 640, height: 480, case_id: "a", label: { rop_binary: 1, rop_stage: 2, aggressive_rop: null, plus_status: null, treated: null }, qc_flags: ["plus_mapping_unverified"], preview: "/files/a.png" },
};

function open(path: string, { signedIn = true, permissions = ALL, answer, search = path === "/image/" ? "?id=i1" : "" }: { search?: string; signedIn?: boolean; permissions?: string[]; answer?: (path: string) => Response | Promise<Response> | undefined } = {}) {
  history.replaceState(null, "", path + search);
  if (signedIn) saveSession({ userId: "u1", token: "t" });
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const p = url.replace(/^\/api/, "");
    if (p === "/me") return reply({ id: "u1", name: "Nguyễn Văn An", org_id: "o", permissions });
    const special = answer?.(p);
    if (special) return special;
    const hit = Object.keys(API).find((k) => p.startsWith(k));
    return hit ? reply(API[hit]) : reply({ detail: "not_found" }, 404);
  }));
  renderApp();
}

async function clean(part: Element = document.body) {
  const r = await axe.run(part, { rules: { "color-contrast": { enabled: false } } });     // jsdom không vẽ; tương phản kiểm ở tokens.test.ts
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html.slice(0, 160)).join(" | ")}`)).toEqual([]);
}

beforeEach(() => { sessionStorage.clear(); vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test("đăng nhập", async () => {
  open("/", { signedIn: false });
  await screen.findByRole("heading", { name: "Đăng nhập" });
  await screen.findByRole("combobox", { name: "Tài khoản" });
  await clean();
  expect([location.pathname, location.search]).toEqual(["/sign-in/", ""]);
  fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));          // chưa chọn ai
  expect((await screen.findByRole("alert")).textContent).toMatch(/Chọn một tài khoản/);
  expect(screen.getByRole("combobox").getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(screen.getByRole("combobox"));
  expect(sessionStorage.length).toBe(0);
  await clean();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "u1" } });
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("region", { name: "Tài khoản này mở được" }).querySelectorAll("li")).toHaveLength(PAGES.length);
  await clean();
});

const token = (p: string) => (p === "/dev/login" ? reply({ token: "t" }) : undefined);

test("chưa đăng nhập mà mở thẳng một trang: đăng nhập xong thì về đúng trang đó, còn nguyên tham số", async () => {
  open("/image/", { signedIn: false, answer: token });
  expect(await screen.findByText("Đăng nhập xong sẽ mở trang Chi tiết ảnh.")).toBeTruthy();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "u1" } });
  fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
  await screen.findByRole("heading", { name: "Chi tiết ảnh", level: 1 });
  expect([location.pathname, location.search]).toEqual(["/image/", "?id=i1"]);
});

test("vào ngay với vai trò", async () => {
  open("/sign-in/", { signedIn: false, answer: token });
  fireEvent.click(await screen.findByRole("button", { name: /bác sĩ.*Nguyễn Văn An/ }));
  await screen.findByRole("heading", { name: "Xin chào Nguyễn Văn An" });
  expect(location.pathname).toBe("/");
});

test("mô phỏng nhận diện: dừng được, và đứng yên khi máy đặt giảm chuyển động", async () => {
  const shown = () => screen.getByRole("img", { name: /Mô phỏng .*nhận diện ROP/ }).getAttribute("src");
  open("/sign-in/", { signedIn: false });
  fireEvent.click(await screen.findByRole("button", { name: "Dừng" }));
  expect(shown()).toBe("/scan-still.webp");
  fireEvent.click(screen.getByRole("button", { name: "Chạy mô phỏng" }));
  expect(shown()).toBe("/scan.webp");
  expect(screen.getByText(/không phải ảnh bệnh nhân/)).toBeTruthy();
  cleanup();
  let calm = true;
  const heard = new Set<() => void>();
  vi.stubGlobal("matchMedia", (q: string) => ({ get matches() { return q.includes("reduced-motion") && calm; }, addEventListener: (_: string, f: () => void) => { if (q.includes("reduced-motion")) heard.add(f); }, removeEventListener: (_: string, f: () => void) => { heard.delete(f); } }));
  open("/sign-in/", { signedIn: false });
  await screen.findByRole("button", { name: "Chạy mô phỏng" });
  expect(shown()).toBe("/scan-still.webp");
  for (const [now, src] of [[false, "/scan.webp"], [true, "/scan-still.webp"]] as const) {          // đổi cài đặt lúc trang đang mở
    calm = now;
    await waitFor(() => {          // trang có thể chưa kịp đăng ký lắng nghe lúc nút vừa hiện ra
      act(() => heard.forEach((f) => f()));
      expect(shown()).toBe(src);
    });
  }
});

test("đăng nhập bị từ chối thì ở lại trang và nói lý do", async () => {
  open("/sign-in/", { signedIn: false, answer: (p) => (p === "/dev/login" ? reply({ detail: "not_found" }, 404) : undefined) });
  fireEvent.click(await screen.findByRole("button", { name: /bác sĩ.*Nguyễn Văn An/ }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Tài khoản này đã bị khóa/);
  expect(location.pathname).toBe("/sign-in/");
});

test("đăng nhập được mà không đọc được quyền thì không để lại token", async () => {
  open("/sign-in/", { signedIn: false, answer: token });
  const base = fetch;
  vi.stubGlobal("fetch", vi.fn((u: string, o?: RequestInit) => (u.endsWith("/me") ? Promise.resolve(reply({}, 500)) : base(u, o))));
  fireEvent.click(await screen.findByRole("button", { name: /bác sĩ.*Nguyễn Văn An/ }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/API không trả lời được/);
  expect(sessionStorage.length).toBe(0);
});

test("chọn người khác trong lúc chờ: phản hồi đến muộn của người trước bị bỏ", async () => {
  const give: Record<string, () => void> = {};
  vi.stubGlobal("fetch", vi.fn((u: string, o?: RequestInit) => {
    if (u.endsWith("/dev/login")) { const { user_id } = JSON.parse(String(o!.body)); return new Promise<Response>((r) => { give[user_id] = () => r(reply({ token: user_id })); }); }
    return Promise.resolve(reply({ id: new Headers(o!.headers).get("Authorization")!.slice(7), org_id: "o", permissions: [] }));
  }));
  let session!: ReturnType<typeof useSession>;
  const Peek = () => { session = useSession(); return <p>{session.me?.id ?? "chưa ai"}</p>; };
  render(<SessionProvider><Peek /></SessionProvider>);
  await act(async () => { session.signIn("u1"); session.signIn("u2"); });
  await act(async () => give.u2());
  await screen.findByText("u2");
  await act(async () => { give.u1(); await new Promise((r) => setTimeout(r, 20)); });
  expect([screen.getByText("u2").textContent, JSON.parse(sessionStorage.getItem("rop.session")!).userId]).toEqual(["u2", "u2"]);
});

test("danh sách tài khoản: đang tải, API chưa mở, lỗi rồi thử lại, và trống", async () => {
  let list: () => Response | Promise<Response> = () => new Promise<Response>(() => {}), mode = "dev";
  const start = () => open("/sign-in/", { signedIn: false, answer: (p) => (p === "/dev/users" ? (list() as Response) : p === "/auth/config" ? reply({ mode }) : undefined) });
  start();
  await screen.findByRole("heading", { name: "Đăng nhập" });
  expect([screen.queryByRole("alert"), screen.queryByRole("button", { name: "Thử lại" })]).toEqual([null, null]);
  cleanup();
  mode = "off";
  start();
  expect((await screen.findByRole("alert")).textContent).toMatch(/DEV_LOGIN=1/);
  mode = "dev";
  list = () => reply([]);
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  expect(await screen.findByText(/chưa có người dùng nào/)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  await clean();
});

test("tài khoản không mở được trang đang định tới thì báo trước", async () => {
  open("/sign-in/", { search: "?redirect=%2Flive%2F", signedIn: false, answer: (p) => (p === "/dev/users" ? reply([{ id: "u1", name: "Nguyễn Văn An", org_id: null, roles: [], permissions: [] }]) : undefined) });
  fireEvent.change(await screen.findByRole("combobox"), { target: { value: "u1" } });
  expect(screen.getByText(/không mở được trang Phát lại trực tiếp, nên sẽ vào trang chính/)).toBeTruthy();
  expect(screen.getByText("Chưa có trang nào.")).toBeTruthy();
});

test("đã đăng nhập mà mở trang đăng nhập thì vào thẳng", async () => {
  open("/sign-in/", { search: "?redirect=%2F" });
  await screen.findByRole("heading", { name: "Xin chào Nguyễn Văn An" });
});

test("phát lại trực tiếp", async () => {
  open("/live/");
  await screen.findByText(/Đang có cảnh báo drift/);
  await clean();
});

test("drift: đang báo, thiếu số đo ở một cửa sổ", async () => {
  open("/drift/");
  await screen.findByText(/Đang có cảnh báo drift về cỡ ảnh/);
  await clean();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "2" } });
  expect(screen.getByText(/không đủ số đo để tính PSI/)).toBeTruthy();
  expect(screen.queryByRole("region", { name: /Phân bố độ sáng/ })).toBeNull();
  await clean();
});

test("dòng thời gian: giả lập có nhãn, chưa rõ không thành không ROP, điểm là điểm có ROP", async () => {
  open("/timeline/");
  await screen.findByRole("heading", { name: /Lượt 1/ });
  expect(screen.getAllByText("Giả lập")).toHaveLength(2);          // ở thẻ số và ở lượt đang chọn
  expect(screen.getByRole("cell", { name: "10%" })).toBeTruthy();
  await clean();
  fireEvent.click(screen.getByRole("button", { name: /^Lượt 2/ }));
  await screen.findByRole("heading", { name: /Lượt 2/ });
  const badges = [...document.querySelectorAll('[data-slot="rop"][data-value="unknown"]')].map((b) => b.textContent);
  expect(badges).toEqual(["Chưa rõ", "Chưa rõ"]);
  expect(screen.getByRole("cell", { name: "Chưa có" })).toBeTruthy();
});

test("chi tiết ảnh: mọi số không chắc đều có nhãn", async () => {
  open("/image/");
  await screen.findByText(/Chuỗi truy vết còn thiếu/);
  await screen.findByText(/Độ giống/);
  for (const t of ["Chưa hiệu chỉnh", "Chưa xác nhận"]) expect(screen.getByText(t)).toBeTruthy();
  expect(screen.getAllByText("Giả lập")).toHaveLength(2);
  await clean();
});

test("thống kê chung: ô ẩn ghi ẩn, bảng có nhãn nhiễu", async () => {
  open("/shared/");
  fireEvent.click(await screen.findByRole("button", { name: "Xem bảng (trừ 0,5 ε)" }));
  await screen.findByText("Có nhiễu");
  expect(screen.getByRole("cell", { name: "ẩn" })).toBeTruthy();
  await clean();
});

test("trang chính: mỗi thẻ có số thật của trang đó; đọc lỗi thì nói lỗi, không hiện 0; không đọc danh sách bệnh nhân", async () => {
  const asked: string[] = [];
  open("/", { answer: (p) => { asked.push(p); return p.startsWith("/uploads") ? reply([]) : p.startsWith("/stats/shared") ? reply({}, 500) : undefined; } });
  const card = async (name: string) => (await screen.findByRole("heading", { level: 2, name })).closest("section")!;
  await waitFor(async () => expect((await card("Phát lại trực tiếp")).textContent).toMatch(/^Phát lại trực tiếp4ảnh có dự đoán trong 15 phút(1 ảnh lỗi)?$/));
  await waitFor(async () => expect((await card("Drift ảnh đầu vào")).textContent).toMatch(/1trên 2 đặc trưng đang báoSố cũ: [\d.]+ ngày chưa so ảnh mới/));
  await waitFor(async () => expect((await card("Tải ảnh")).textContent).toMatch(/chưa tải ảnh nào/));
  await waitFor(async () => expect((await card("Thống kê chung")).textContent).toMatch(/Chưa đọc được số/));
  expect((await card("Dòng thời gian bệnh nhân")).textContent).not.toMatch(/\d/);
  expect(asked.some((p) => p.includes("/patients"))).toBe(false);
  await clean();
  cleanup();
  const calls: string[] = [];
  open("/", { permissions: ["ORG_STATS_VIEW"], answer: (p) => { calls.push(p); return undefined; } });
  await card("Drift ảnh đầu vào");
  await waitFor(() => expect(calls.length).toBe(2));
  expect(calls.every((p) => p.startsWith("/orgs/o/"))).toBe(true);          // không gọi API của trang không có quyền
});

test("trang chính: chưa so được cửa sổ nào thì không hiện số 0; ảnh chưa có mô hình là đang chờ, không phải cần xem lại", async () => {
  const drift = { ...(API["/orgs/o/drift"] as object), last: Date.now() / 1000 };
  const up = (state: string, prediction: string | null) => ({ upload_id: `${state}${prediction}`, state, prediction, reason: null, at: 1.7e9, thumb: null, image_id: "i1", eye: null, case_code: null, existed: false });
  const show = (d: object) => open("/", { answer: (p) => (p === "/orgs/o/drift" ? reply(d) : p.startsWith("/uploads") ? reply([up("ready", "unavailable"), up("ready", "none"), up("rejected", null), up("ready", "done")]) : undefined) });
  const card = async (name: string) => (await screen.findByRole("heading", { level: 2, name })).closest("section")!;
  show({ ...drift, windows: [], alert: [], closed: 0 });
  await waitFor(async () => expect((await card("Drift ảnh đầu vào")).textContent).toBe("Drift ảnh đầu vàoChưa đủ ảnh để so: mới có 3 trên 100 ảnh của cửa sổ đầu tiên."));
  await waitFor(async () => expect((await card("Tải ảnh")).textContent).toBe("Tải ảnh2ảnh đang chờ1 ảnh cần xem lại"));
  cleanup();
  show(drift);
  await waitFor(async () => expect((await card("Drift ảnh đầu vào")).textContent).toBe("Drift ảnh đầu vào1trên 2 đặc trưng đang báoĐang báo"));
});

const EACH = [["trực tiếp", "/live/"], ["dòng thời gian", "/timeline/"], ["thống kê", "/shared/"], ["ảnh", "/image/"], ["tải ảnh", "/upload/"], ["tra cứu ảnh", "/explore/"]];

test.each(EACH)("%s: có trạng thái đang tải, lỗi và không có quyền", async (_, path) => {
  open(path, { answer: () => new Promise<Response>(() => {}) });
  expect((await screen.findAllByText("Đang tải…")).length).toBeGreaterThan(0);
  await screen.findByRole("button", { name: /^Tài khoản/ });
  expect(screen.getAllByText("Đang tải…").length).toBeGreaterThan(0);          // khung chờ của chính trang, không phải của bước đăng nhập
  await clean();
  cleanup();
  open(path, { answer: () => reply({}, 500) });
  expect((await screen.findAllByRole("alert"))[0].textContent).toMatch(/API không trả lời được/);
  await clean();
  cleanup();
  open(path, { permissions: [] });
  expect(await screen.findByText(/không có quyền xem trang này/)).toBeTruthy();
  await clean();
});

test.each(EACH)("%s: hết phiên thì dẫn tới trang đăng nhập", async (_, path) => {
  open(path, { answer: (p) => (p === "/dev/users" ? undefined : p.startsWith("/dev/login") ? reply({}, 404) : reply({ detail: "invalid_token" }, 401)) });
  fireEvent.click((await screen.findAllByRole("link", { name: "Tới trang đăng nhập" }))[0]);
  await screen.findByRole("heading", { name: "Đăng nhập", level: 1 });
  expect(screen.getAllByRole("alert").map((a) => a.textContent).join()).toMatch(/đã bị khóa/);          // lý do không mất khi chuyển trang
  expect([sessionStorage.length, new URLSearchParams(location.search).get("redirect")]).toEqual([0, path === "/" ? null : path + (path === "/image/" ? "?id=i1" : "")]);
});

test("menu trên màn hình nhỏ mở được và đóng lại sau khi chọn trang", async () => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("max-width"), addEventListener() {}, removeEventListener() {} }));
  open("/live/");
  const opener = await screen.findByRole("button", { name: "Mở menu" });
  opener.focus();
  fireEvent.click(opener);
  await screen.findByRole("dialog");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });          // một lần Esc là đóng, tiêu điểm về nút mở
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(opener));
  fireEvent.click(opener);
  const menu = await screen.findByRole("dialog");
  await clean();
  fireEvent.click([...menu.querySelectorAll("a")].find((a) => a.textContent === "Thống kê chung")!);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(await screen.findByRole("heading", { level: 1, name: "Thống kê chung" })).toBeTruthy();
  expect(location.pathname).toBe("/shared/");
});

test("mọi trang trong menu đều mở được, đặt tên cửa sổ và đưa tiêu điểm về nội dung", async () => {
  open("/");
  await screen.findByRole("heading", { name: /Xin chào/ });
  const menu = screen.getByRole("navigation", { name: "Các trang" });
  for (const p of PAGES) {
    fireEvent.click([...menu.querySelectorAll("a")].find((a) => a.getAttribute("href") === p.href)!);
    await waitFor(() => expect(document.title).toBe(`${p.name} · ROP`));
    expect(await screen.findByRole("heading", { level: 1, name: p.name })).toBeTruthy();
    expect(document.activeElement?.id).toBe("main");
    expect(menu.querySelectorAll('[aria-current="page"]')).toHaveLength(1);
    expect(menu.querySelector('[aria-current="page"]')!.textContent).toBe(p.name);
  }
});

test("địa chỉ: trang lạ báo không có, mã ảnh toàn chữ số vẫn là chữ", async () => {
  open("/khong-co/");
  expect(await screen.findByRole("heading", { name: "Không có trang này" })).toBeTruthy();
  await clean();
  cleanup();
  const asked: string[] = [];
  open("/image/", { search: "?id=0012e45", answer: (p) => { asked.push(p); return undefined; } });
  await waitFor(() => expect(asked).toContain("/images/0012e45"));
  cleanup();
  open("/upload/abc/");
  await screen.findByRole("heading", { name: "Không có trang này" });
  expect([document.title, document.querySelector('[aria-current="page"]')]).toEqual(["ROP", null]);
  expect(IMAGE_PAGE.href).toBe("/image/");
});

test("dòng thời gian trả lời muộn không kéo người dùng khỏi trang họ vừa chọn", async () => {
  let answer = (_: Response) => {};
  open("/timeline/", { answer: (p) => (p.startsWith("/cases/") ? new Promise<Response>((r) => { answer = r; }) : undefined) });
  await screen.findByRole("combobox");
  const menu = screen.getByRole("navigation", { name: "Các trang" });
  fireEvent.click([...menu.querySelectorAll("a")].find((a) => a.textContent === "Drift ảnh đầu vào")!);
  answer(reply(API["/cases/a/timeline"]));
  expect(await screen.findByRole("heading", { level: 1, name: "Drift ảnh đầu vào" })).toBeTruthy();
  await new Promise((r) => setTimeout(r, 50));
  expect(location.pathname).toBe("/drift/");
});

test("tìm nhanh: Ctrl+K, gõ tên trang rồi Enter; chỉ có trang được phép", async () => {
  open("/", { permissions: ["ORG_STATS_VIEW"] });
  await screen.findByRole("heading", { name: /Xin chào/ });
  fireEvent.keyDown(window, { key: "k", ctrlKey: true });
  fireEvent.change(await screen.findByRole("combobox", { name: "Tìm nhanh" }), { target: { value: "phat lai" } });          // không cần gõ dấu
  expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["Phát lại trực tiếp"]);
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  const opener = screen.getByRole("button", { name: "Tìm trang" });
  opener.focus();
  fireEvent.click(opener);
  fireEvent.keyDown(await screen.findByRole("combobox", { name: "Tìm nhanh" }), { key: "Escape" });
  await waitFor(() => expect(document.activeElement).toBe(opener));
  fireEvent.click(opener);
  const box = await screen.findByRole("combobox", { name: "Tìm nhanh" });
  expect(screen.queryByRole("option", { name: "Thống kê chung" })).toBeNull();
  await clean();
  fireEvent.change(box, { target: { value: "drift" } });
  fireEvent.keyDown(box, { key: "Enter" });
  expect(await screen.findByRole("heading", { level: 1, name: "Drift ảnh đầu vào" })).toBeTruthy();
});

test("đổi nền: chọn tối thì cả trang đổi và máy nhớ lựa chọn", async () => {
  open("/");
  await screen.findByRole("heading", { name: /Xin chào/ });
  const pressed = await screen.findByRole("button", { name: "Đổi nền sáng hoặc tối" });
  fireEvent.keyDown(pressed, { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitemradio", { name: "Nền tối" }));
  expect([document.documentElement.classList.contains("dark"), localStorage.getItem("rop.theme")]).toEqual([true, "dark"]);
  await new Promise((r) => setTimeout(r, 30));          // menu đóng hẳn rồi mới mở lại, như khi người dùng bấm
  fireEvent.keyDown(pressed, { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitemradio", { name: "Nền sáng" }));
  expect(document.documentElement.classList.contains("dark")).toBe(false);
});

test("tự đăng xuất thì về trang đăng nhập, không hẹn quay lại trang cũ", async () => {
  open("/live/");
  fireEvent.keyDown(await screen.findByRole("button", { name: "Tài khoản Nguyễn Văn An" }), { key: "Enter" });
  await clean(await screen.findByRole("menu"));          // menu gắn thẳng vào body, ngoài các vùng của trang
  fireEvent.click(await screen.findByRole("menuitem", { name: "Đăng xuất" }));
  await screen.findByRole("heading", { name: "Đăng nhập", level: 1 });
  expect([location.pathname, location.search]).toEqual(["/sign-in/", ""]);
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(sessionStorage.length).toBe(0);
});

test("một phần trống: mỗi trang nói vì sao", async () => {
  open("/live/", { answer: (p) => (p.startsWith("/orgs/o/live") ? reply({ ...(API["/orgs/o/live"] as object), total: { ...row, queued: 0, done: 0, failed: 0, rop: 0 } }) : undefined) });
  expect(await screen.findByText(/Chưa có ảnh nào trong 15 phút qua/)).toBeTruthy();
  cleanup();
  open("/timeline/", { answer: (p) => (p.startsWith("/orgs/o/patients") ? reply([]) : undefined) });
  expect(await screen.findByText(/không có bệnh nhân nào khám từ hai lượt/)).toBeTruthy();
  cleanup();
  open("/image/", { answer: (p) => (p.includes("/similar") ? reply({ backbone_version: "b", simulated: false, results: [] }) : undefined) });
  expect(await screen.findByText("Không có ảnh nào khác để so.")).toBeTruthy();
});

test("một phần lỗi: phần còn lại vẫn dùng được", async () => {
  open("/image/", { answer: (p) => (p.includes("/similar") ? reply({}, 500) : undefined) });
  await screen.findByText(/Chuỗi truy vết còn thiếu/);
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(screen.getByText("Có ROP")).toBeTruthy();
  cleanup();
  open("/timeline/", { answer: (p) => (p.startsWith("/cases/") ? reply({}, 500) : undefined) });
  await screen.findByRole("alert");
  expect(screen.getByRole("combobox")).toBeTruthy();
  cleanup();
  open("/shared/", { answer: (p) => (p.startsWith("/stats/shared/") ? reply({}, 500) : undefined) });
  fireEvent.click(await screen.findByRole("button", { name: /Xem bảng/ }));
  await screen.findByRole("alert");
  expect(screen.getByRole("button", { name: /Xem bảng/ })).toBeTruthy();
  cleanup();
  let n = 0;
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"], shouldAdvanceTime: true, advanceTimeDelta: 100 });
  try {
    open("/live/", { answer: (p) => (p.startsWith("/orgs/o/live") && ++n > 1 ? reply({}, 500) : undefined) });
    expect(await screen.findByText(/đọc lại mỗi 3 giây/)).toBeTruthy();
    await vi.advanceTimersByTimeAsync(3100);
    expect(await screen.findByText(/lần đọc được gần nhất/)).toBeTruthy();
    expect(screen.queryByText(/đọc lại mỗi 3 giây/)).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

test("lượt có ảnh không ROP lẫn ảnh chưa rõ được vẽ viền đứt, không vẽ như không ROP", async () => {
  const mixed = visit("a", { ...label, rop: false, max_stage: null, plus_status: null }, [{ ...one, rop_binary: 0, rop_stage: null }, { ...one, image_id: "i2", rop_binary: null, rop_stage: null }]);
  open("/timeline/", { answer: (p) => (p.startsWith("/cases/") ? reply({ ...(API["/cases/a/timeline"] as object), visits: [mixed], events: [], warnings: [] }) : undefined) });
  await screen.findByRole("heading", { name: /Lượt 1/ });
  expect([...document.querySelectorAll(".visit circle")].map((c) => c.getAttribute("class"))).toEqual(["mark unknown"]);
  expect(document.querySelector("dl [data-slot=rop]")!.getAttribute("data-value")).toBe("unknown");
});
