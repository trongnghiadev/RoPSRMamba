import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import DriftPage from "@/app/drift/page";
import ImagePage from "@/app/image/page";
import LivePage from "@/app/live/page";
import SharedPage from "@/app/shared/page";
import TimelinePage from "@/app/timeline/page";
import { saveSession } from "@/lib/api";
import { usePoll } from "@/lib/poll";
import { SessionProvider } from "@/lib/session";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(location.search), usePathname: () => location.pathname }));

const ALL = ["IMAGE_VIEW", "ORG_STATS_VIEW", "CASE_READ", "RESULT_VIEW", "COMPARE_VIEW", "CROSS_ORG_AGGREGATE"];
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
type Routes = Record<string, (init?: RequestInit) => Response | Promise<Response>>;

function open(page: React.ReactElement, routes: Routes, permissions = ALL) {
  saveSession({ userId: "u", token: "t" });
  const f = vi.fn((url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    if (path === "/me") return Promise.resolve(reply({ id: "u", org_id: "o", permissions }));
    const hit = Object.keys(routes).find((k) => path.startsWith(k));
    return Promise.resolve(hit ? routes[hit](init) : reply({ detail: "not_found" }, 404));
  });
  vi.stubGlobal("fetch", f);
  render(<SessionProvider>{page}</SessionProvider>);
  return f;
}

beforeEach(() => history.replaceState(null, "", "/"));
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); sessionStorage.clear(); });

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

const image = { image_id: "i1", source: "shenzhen", device: "RetCam", eye: null, width: 640, height: 480, case_id: "c1", label: { rop_binary: null, rop_stage: null, aggressive_rop: null, plus_status: null, treated: true }, qc_flags: [], preview: "/files/a.png?sig=1" };
const pred = { model_version: "m:1", pred: "rop", confidence: 0.9, probs: { ensemble: 0.9 }, threshold: 0.5, calibrated: false, flags: ["too_dark"], simulated: false };
const cam = { url: "https://s3.invalid/cam.webp", model_version: "m:1", share: 0.4, peak: 1, empty: false };
const openImage = (routes: Routes, over: Routes = {}) => {
  history.replaceState(null, "", "/image/?id=i1");
  return open(<ImagePage />, { ...routes, "/images/i1/similar": () => reply({ detail: "no_vector" }, 404), "/images/i1/lineage": () => reply({ detail: "no_prediction" }, 404), "/images/i1/prediction": () => reply(pred), "/images/i1": () => reply(image), ...over });
};

test("ảnh: nhãn chưa rõ không thành không ROP; một phần lỗi không làm mất cả trang", async () => {
  openImage({});
  expect(await screen.findByText("Chưa rõ, đã điều trị")).toBeTruthy();
  expect(await screen.findByText("ảnh quá tối")).toBeTruthy();
  expect(await screen.findByText(/chưa có vector đặc trưng/)).toBeTruthy();
  expect(screen.getByAltText(/sau tiền xử lý/).getAttribute("src")).toBe("/api/files/a.png?sig=1");
});

const isPost = (o?: RequestInit) => o?.method === "POST";
/** GET chỉ có kết quả sau khi job xong; POST chỉ trả mã job. */
function camApi({ model = "m:1", steps = 1, hold }: { model?: string; steps?: number; hold?: Promise<void> } = {}) {
  let polls = 0;
  const routes: Routes = {
    "/jobs/j1": async () => { await hold; return reply({ status: ++polls > steps ? "succeeded" : "running", error: null }); },
    "/images/i1/gradcam": (o) => isPost(o) ? reply({ ready: false, job_id: "j1", model_version: model }, 202) : polls > steps ? reply({ ...cam, model_version: model }) : reply({ detail: "no_gradcam" }, 404),
  };
  return routes;
}
const camButton = async () => {
  await waitFor(() => expect((screen.getByRole("button", { name: "Grad-CAM" }) as HTMLButtonElement).disabled).toBe(false));
  return screen.getByRole("button", { name: "Grad-CAM" });
};

test("ảnh: Grad-CAM gửi một yêu cầu, chờ job xong rồi mới hiện", async () => {
  const f = openImage(camApi());
  const button = await camButton();
  fireEvent.click(button);
  fireEvent.click(button);
  expect((await screen.findByAltText(/bản đồ nhiệt/, {}, { timeout: 3000 })).getAttribute("src")).toBe(cam.url);
  expect(f.mock.calls.filter(([, o]) => isPost(o))).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Ảnh" }));
  expect(screen.queryByAltText(/bản đồ nhiệt/)).toBeNull();
});

test("ảnh: đổi mô hình giữa chừng thì không đặt bản đồ của mô hình mới cạnh dự đoán cũ", async () => {
  openImage(camApi({ model: "m:2", steps: 0 }));
  fireEvent.click(await camButton());
  expect(await screen.findByText(/Mô hình đang dùng vừa được đổi/)).toBeTruthy();
  expect(screen.queryByAltText(/bản đồ nhiệt/)).toBeNull();
});

test("ảnh: bấm lại Ảnh trong lúc chờ thì không bị kéo sang bản đồ", async () => {
  let go!: () => void;
  openImage(camApi({ steps: 0, hold: new Promise<void>((r) => { go = r; }) }));
  fireEvent.click(await camButton());
  await screen.findByRole("button", { name: "Đang tính…" });
  fireEvent.click(screen.getByRole("button", { name: "Ảnh" }));
  go();
  const button = await camButton();                                    // tính xong
  expect(screen.queryByAltText(/bản đồ nhiệt/)).toBeNull();
  fireEvent.click(button);
  expect(await screen.findByAltText(/bản đồ nhiệt/)).toBeTruthy();
});

test("ảnh: Grad-CAM hỏng thì nói lý do và giữ ảnh trên trang", async () => {
  openImage({ "/jobs/j1": () => reply({ status: "failed", error: "1 ảnh lỗi", results: [{ image_id: "i1", error: "prediction_mismatch" }] }),
    "/images/i1/gradcam": () => reply({ ready: false, job_id: "j1", model_version: "m:1" }) });
  fireEvent.click(await camButton());
  expect(await screen.findByText(/không khớp với dự đoán đã lưu/)).toBeTruthy();
  expect(screen.getByAltText(/sau tiền xử lý/)).toBeTruthy();
});

test("ảnh: đường dẫn hết hạn thì xin lại một lần, vẫn hỏng thì báo", async () => {
  let n = 0;
  openImage({}, { "/images/i1": () => reply({ ...image, preview: `/files/a.png?sig=${++n}` }) });
  fireEvent.error(await screen.findByAltText(/sau tiền xử lý/));
  await waitFor(() => expect(screen.getByAltText(/sau tiền xử lý/).getAttribute("src")).toBe("/api/files/a.png?sig=2"));
  fireEvent.error(screen.getByAltText(/sau tiền xử lý/));
  expect(await screen.findByText(/Không tải được ảnh/)).toBeTruthy();
  expect(n).toBe(2);
});

test("ảnh: nhãn plus chưa xác nhận và ảnh chưa có dự đoán vẫn có lưu ý", async () => {
  openImage({}, { "/images/i1/prediction": () => reply({ detail: "no_prediction" }, 404),
    "/images/i1": () => reply({ ...image, qc_flags: ["plus_mapping_unverified", "too_dark", "no_patient_id"], label: { ...image.label, plus_status: "plus", treated: null } }) });
  expect(await screen.findByText(/Chưa rõ, plus/)).toBeTruthy();
  expect(screen.getByText(/chưa được xác nhận/)).toBeTruthy();
  expect(screen.getByText("ảnh quá tối")).toBeTruthy();
  expect(await screen.findByText(/Chưa có dự đoán của mô hình đang dùng/)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Grad-CAM" }) as HTMLButtonElement).disabled).toBe(true);
});

const feature = { edges: [10, 20], counts: [5, 5, 5], threshold: 0.5 };
const win = (psi: number | null, alert: string[] = [], counts = [0, 0, 100]) => ({ from: 1.7e9, to: 1.7e9 + 60, psi: { brightness: psi }, alert, counts: { brightness: counts } });
const drifted = (o = {}) => ({ watched: true, window: 100, consecutive: 2, images: 37, since: 1.7e9, last: Date.now() / 1000, closed: 2, alert: [], features: { brightness: feature }, windows: [win(0.1, [], [40, 30, 30]), win(0.2)], ...o });

test("drift: chưa theo dõi thì không nói là không lệch", async () => {
  open(<DriftPage />, { "/orgs/o/drift": () => reply({ watched: false }) });
  expect(await screen.findByText(/Ảnh lệch có thể không được báo/)).toBeTruthy();
  expect(screen.queryByText(/Không có cảnh báo/)).toBeNull();
});

test("drift: Redis lỗi thì báo, không nói là không lệch", async () => {
  open(<DriftPage />, { "/orgs/o/drift": () => reply({ detail: "live_unavailable" }, 503) });
  expect(await screen.findByText(/Redis đang lỗi/)).toBeTruthy();
  expect(screen.queryByText(/Không có cảnh báo/)).toBeNull();
});

test("drift: chưa đủ ảnh thì nói rõ, không vẽ biểu đồ trống", async () => {
  open(<DriftPage />, { "/orgs/o/drift": () => reply(drifted({ closed: 0, windows: [] })) });
  expect(await screen.findByText(/mới có 37 trên 100 ảnh/)).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
});

test("drift: chọn cửa sổ khác thì phân bố đổi theo, số thứ tự tính cả cửa sổ đã bỏ khỏi lịch sử", async () => {
  open(<DriftPage />, { "/orgs/o/drift": () => reply(drifted({ closed: 12 })) });
  expect(await screen.findByRole("region", { name: "Phân bố độ sáng ở cửa sổ 12" })).toBeTruthy();
  expect(screen.getByText(/Không có cảnh báo drift ở cửa sổ mới nhất/)).toBeTruthy();
  expect(screen.getByRole("row", { name: "Từ 20 100% 33%" })).toBeTruthy();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "11" } });
  expect(screen.getByRole("region", { name: "Phân bố độ sáng ở cửa sổ 11" })).toBeTruthy();
  expect(screen.getByRole("row", { name: "Dưới 10 40% 33%" })).toBeTruthy();
});

test("drift: không có quyền thì không gọi API", async () => {
  const f = open(<DriftPage />, {}, ["CASE_READ"]);
  expect(await screen.findByText(/không có quyền xem trang này/)).toBeTruthy();
  expect(f.mock.calls.some(([u]) => u.includes("/drift"))).toBe(false);
});

test("drift: bấm biểu đồ thì chọn đúng cửa sổ; nói đúng vượt hay không vượt ngưỡng; mốc mới thì bỏ lựa chọn cũ", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let d = drifted({ closed: 12, windows: [win(0.9), win(0.2)] });
  open(<DriftPage />, { "/orgs/o/drift": () => reply(d) });
  const line = (n: number) => screen.getByText((_, e) => e?.tagName === "P" && e.textContent!.startsWith(`Cửa sổ ${n}:`)).textContent;
  await screen.findByRole("combobox");
  expect(line(12)).toMatch(/PSI 0,2, không vượt ngưỡng 0,5\./);
  fireEvent.click(document.querySelectorAll("svg.plot .dot")[0]);
  expect(line(11)).toMatch(/PSI 0,9, vượt ngưỡng 0,5\./);
  d = drifted({ closed: 1, windows: [win(0.3)] });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(line(1)).toMatch(/PSI 0,3/);
  d = drifted({ closed: 12, windows: [win(0.9), win(0.2)] });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(line(12)).toMatch(/PSI 0,2/);
});

test("đọc định kỳ: lỗi thì giữ số cũ rồi tự hết lỗi, thẻ ẩn thì không đọc, đổi đường dẫn thì đọc ngay, hết quyền thì dừng", async () => {
  vi.useFakeTimers();
  saveSession({ userId: "u", token: "t" });
  let status = 200;
  const f = vi.fn(async (url: string) => reply(status === 200 ? url : { detail: "x" }, status));
  vi.stubGlobal("fetch", f);
  const go = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  const { result, rerender } = renderHook(({ path }) => usePoll<string>(path, 3), { initialProps: { path: "/a" } });
  await go(0);
  expect([result.current.data, f.mock.calls.length]).toEqual(["/api/a", 1]);
  status = 500;
  await go(3000);
  expect([result.current.data, !!result.current.error]).toEqual(["/api/a", true]);
  status = 200;
  await go(9000);
  expect(f).toHaveBeenCalledTimes(2);
  await go(1000);
  expect([f.mock.calls.length, result.current.error]).toEqual([3, null]);
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  await go(9000);
  expect(f).toHaveBeenCalledTimes(3);
  hidden.mockRestore();
  rerender({ path: "/b" });
  await go(0);
  expect(result.current.data).toBe("/api/b");
  status = 403;
  await go(3000);
  const n = f.mock.calls.length;
  await go(60_000);
  expect(f).toHaveBeenCalledTimes(n);
});

test("drift: nói rõ đặc trưng nào không được theo dõi, và không nói gì khi theo dõi đủ", async () => {
  const watching = (names: string[]) => () => {
    const all = <T,>(x: T) => Object.fromEntries(names.map((f) => [f, x]));
    return reply(drifted({ features: all(feature), windows: [{ ...win(0.1), psi: all(0.1), counts: all([40, 30, 30]) }], closed: 1 }));
  };
  open(<DriftPage />, { "/orgs/o/drift": watching(["brightness", "blur_lapvar"]) });
  expect(await screen.findByText(/^Không theo dõi cỡ ảnh ở đơn vị này/)).toBeTruthy();
  cleanup();
  open(<DriftPage />, { "/orgs/o/drift": watching(["brightness", "blur_lapvar", "resolution"]) });
  await screen.findByRole("combobox");
  expect(screen.queryByText(/^Không theo dõi/)).toBeNull();
});
