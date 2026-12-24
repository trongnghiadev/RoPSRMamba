import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import LivePage from "@/app/live/page";
import SharedPage from "@/app/shared/page";
import TimelinePage from "@/app/timeline/page";
import { saveSession } from "@/lib/api";
import { SessionProvider } from "@/lib/session";

const ALL = ["ORG_STATS_VIEW", "CASE_READ", "RESULT_VIEW", "COMPARE_VIEW", "CROSS_ORG_AGGREGATE"];
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
type Routes = Record<string, () => Response | Promise<Response>>;

function open(page: React.ReactElement, routes: Routes, permissions = ALL) {
  saveSession({ userId: "u", token: "t" });
  const f = vi.fn((url: string) => {
    const path = url.replace(/^\/api/, "");
    if (path === "/me") return Promise.resolve(reply({ id: "u", org_id: "o", permissions }));
    const hit = Object.keys(routes).find((k) => path.startsWith(k));
    return Promise.resolve(hit ? routes[hit]() : reply({ detail: "not_found" }, 404));
  });
  vi.stubGlobal("fetch", f);
  render(<SessionProvider>{page}</SessionProvider>);
  return f;
}

beforeEach(() => history.replaceState(null, "", "/"));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear(); });

const live = (o = {}, total = {}) => ({
  minutes: [{ minute: 1.7e9, queued: 5, done: 4, failed: 0, rop: 1, low_confidence: 0, drift: 0 }], total: { queued: 5, done: 4, failed: 0, rop: 1, low_confidence: 0, drift: 0, ...total },
  waiting: 1, latency_s: { p50: 3, p95: 8, over_max: 0 }, drift_now: false, drift_watched: true, cost_usd_estimate: 0, ...o,
});

test("live: chỉ nói không có drift khi có theo dõi", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply(live({ drift_watched: false })) });
  expect(await screen.findByText(/chưa được theo dõi drift/)).toBeTruthy();
  expect(screen.queryByText(/Không có cảnh báo drift/)).toBeNull();
});

test("live: khoảng đang xem không có ảnh thì không nhắc cảnh báo cũ", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply(live({ drift_now: true }, { queued: 0, done: 0, rop: 0 })) });
  expect(await screen.findByText(/Chưa có ảnh nào trong 15 phút/)).toBeTruthy();
  expect(screen.queryByText(/Đang có cảnh báo drift/)).toBeNull();
});

test("live: Redis lỗi thì báo, không hiện số 0", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply({ detail: "live_unavailable" }, 503) });
  expect(await screen.findByText(/Redis đang lỗi/)).toBeTruthy();
  expect(screen.queryByText("Lỗi")).toBeNull();
});

const visit = (id: string, device: string) => ({
  case_id: id, case_code: id, device, exam_date: "2020-01-01T00:00:00", exam_date_simulated: true, pma_weeks: 30, pma_simulated: false,
  label: { rop: false, max_stage: null, aggressive_rop: null, plus_status: null, treated: null }, prediction: null,
  images: [{ image_id: `i-${id}`, eye: null, rop_binary: 0, rop_stage: null, pred: null, confidence: null, low_confidence: null }],
});
const timeline = (v: object) => ({ patient_known: true, ga_weeks: 27, axis: "pma", eye_known: false, model_version: null, visits: [v], events: [], warnings: [] });

test("timeline: đổi bệnh nhân thì hình của người cũ biến mất ngay", async () => {
  open(<TimelinePage />, {
    "/orgs/o/patients": () => reply([{ case_id: "a", visits: 2, ga_weeks: 27 }, { case_id: "b", visits: 2, ga_weeks: 28 }]),
    "/cases/a/": () => reply(timeline(visit("a", "Máy A"))), "/cases/b/": () => new Promise<Response>(() => {}),
  });
  expect(await screen.findByText(/Máy A/)).toBeTruthy();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "b" } });
  await waitFor(() => expect(screen.queryByText(/Máy A/)).toBeNull());
  expect(screen.getByText("Đang tải…")).toBeTruthy();
});

test("shared: hết ngân sách thì báo cạnh bảng đã hỏi; ngày giả lập được nói rõ", async () => {
  let broke = false;
  const table = { template: "cases_by_month", month: "2026-04", epsilon: 0.5, year: 2022, orgs_included: ["o", "p", "q"], k_min: 5, shown_from: 13, count_margin_95: 6, charged: true, epsilon_remaining: 0,
    cells: [{ month: "1", hidden: true }, { month: "2", hidden: false, patients: 20 }] };
  open(<SharedPage />, {
    "/stats/shared/": () => (broke ? reply({ detail: "privacy_budget_exhausted" }, 429) : reply(table)),
    "/stats/shared": () => reply({ epsilon_remaining: 0.5, epsilon_budget: 2, templates: [{ id: "cases_by_month", title: "Theo tháng", epsilon: 0.5, needs_year: true, note: "Ngày khám là giả lập" }] }),
  });
  fireEvent.click(await screen.findByRole("button", { name: /Xem bảng/ }));
  expect(await screen.findByText(/Ngày khám là giả lập/)).toBeTruthy();
  expect(screen.getByText("20 ± 6")).toBeTruthy();
  broke = true;
  await waitFor(() => expect((screen.getByRole("button", { name: /Xem bảng/ }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: /Xem bảng/ }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/không đủ/);
});

test("thiếu quyền thì không gọi API của trang", async () => {
  const f = open(<SharedPage />, {}, ["CASE_READ"]);
  expect(await screen.findByText(/không có quyền xem trang này/)).toBeTruthy();
  expect(f.mock.calls.every(([u]) => u === "/api/me")).toBe(true);
});
