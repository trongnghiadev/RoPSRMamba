import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import DriftPage from "@/features/drift";
import HomePage from "@/features/home";
import ImagePage from "@/features/image";
import LivePage from "@/features/live";
import SharedPage from "@/features/shared";
import TimelinePage from "@/features/timeline";
import { Num } from "@/components/Card";
import { Wave } from "@/features/live/LiveCards";
import { saveSession } from "@/lib/api";
import { beside, share } from "@/lib/format";
import { usePoll } from "@/lib/poll";
import { newClient } from "@/lib/query";
import { renderPage } from "./app";

const ALL = ["IMAGE_VIEW", "ORG_STATS_VIEW", "CASE_READ", "RESULT_VIEW", "COMPARE_VIEW", "CROSS_ORG_AGGREGATE"];
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
type Routes = Record<string, (init?: RequestInit) => Response | Promise<Response>>;

function open(page: React.ReactElement, routes: Routes, permissions = ALL) {
  saveSession({ userId: "u", token: "t" });
  const f = vi.fn((url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    if (path === "/me") return Promise.resolve(reply({ id: "u", name: "Nguyễn Văn An", org_id: "o", permissions }));
    const hit = Object.keys(routes).find((k) => path.startsWith(k));
    return Promise.resolve(hit ? routes[hit](init) : reply({ detail: "not_found" }, 404));
  });
  vi.stubGlobal("fetch", f);
  renderPage(page);
  return f;
}

beforeEach(() => history.replaceState(null, "", "/"));
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); sessionStorage.clear(); });

const minutes = (n: number) => Array.from({ length: n }, (_, i) => ({ minute: 1.7e9 - 60 * (n - 1 - i), queued: 5, done: 4, failed: 0, rop: 1, low_confidence: 0, drift: 0 }));
const live = (o = {}, total = {}) => ({
  minutes: minutes(15), total: { queued: 5, done: 4, failed: 0, rop: 1, low_confidence: 0, drift: 0, ...total },
  waiting: 1, latency_s: { p50: 3, p95: 8, over_max: 0 }, drift_now: false, drift_watched: true, cost_usd_estimate: 0, ...o,
});

test("live: chỉ nói không có drift khi có theo dõi", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply(live({ drift_watched: false })) });
  expect(await screen.findByText(/chưa được theo dõi drift/)).toBeTruthy();
  expect(screen.queryByText(/Không có cảnh báo drift/)).toBeNull();
});

test("live: chưa ảnh nào xong, hay chưa theo dõi drift, thì 0 lỗi không phải là ổn", async () => {
  const look = (name: string) => screen.getByRole("heading", { name, level: 3 }).closest("section")!.className.match(/tile-\w+/)![0];
  for (const [o, total, want] of [[{ drift_watched: true }, { queued: 5, done: 0, rop: 0, failed: 0, drift: 0 }, ["tile-sand", "tile-sand"]], [{ drift_watched: false }, { queued: 5, done: 5, failed: 0, drift: 0 }, ["tile-kelp", "tile-sand"]],
    [{ drift_watched: true }, { queued: 5, done: 5, failed: 1, drift: 0 }, ["tile-coral", "tile-kelp"]]] as const) {
    open(<LivePage />, { "/orgs/o/live": () => reply(live(o, total)) });
    await screen.findByRole("heading", { name: "Lỗi", level: 3 });
    expect(["Lỗi", "Bị báo drift"].map(look)).toEqual(want);
    cleanup();
  }
});

test("live: khoảng đang xem không có ảnh thì không nhắc cảnh báo cũ", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply(live({ drift_now: true }, { queued: 0, done: 0, rop: 0 })) });
  expect(await screen.findByText(/Chưa có ảnh nào trong 15 phút/)).toBeTruthy();
  expect(screen.queryByText(/Đang có cảnh báo drift/)).toBeNull();
});

test("live: điểm sáng chỉ đổi màu khi có cảnh báo drift và có ảnh", async () => {
  const alert = () => document.querySelector(".hotspot")!.classList.contains("alert");
  for (const [o, total, want] of [[{}, {}, false], [{ drift_now: true }, {}, true], [{ drift_now: true }, { queued: 0, done: 0, rop: 0 }, false]] as const) {
    open(<LivePage />, { "/orgs/o/live": () => reply(live(o, total)) });
    await waitFor(() => expect(document.querySelector(".hotspot")).toBeTruthy());
    expect(alert()).toBe(want);
    cleanup();
  }
});

test("live: đổi khoảng xem mà đọc lỗi thì số cũ vẫn ghi đúng khoảng của nó", async () => {
  open(<LivePage />, { "/orgs/o/live?minutes=15": () => reply(live()), "/orgs/o/live?minutes=60": () => reply({}, 500) });
  expect(await screen.findByText("ảnh có dự đoán trong 15 phút")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^60/ }));
  expect(await screen.findByText(/lần đọc được gần nhất/)).toBeTruthy();
  expect(screen.getByText("ảnh có dự đoán trong 15 phút")).toBeTruthy();
  expect(screen.queryByText(/trong 60 phút/)).toBeNull();
});

test("biểu đồ sóng: giữ đúng phút đã chạm khi có phút mới, bỏ chọn khi phút đó ra khỏi khoảng xem", () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ left: 0, width: 340 } as DOMRect);
  const rows = minutes(60).map((r, i) => ({ ...r, queued: i }));
  const { container, rerender } = render(<Wave rows={rows} />);
  const text = () => container.querySelector("figcaption")!.textContent!;
  fireEvent.pointerDown(container.querySelector("svg")!, { clientX: 100, pointerType: "touch" });
  const before = text();
  expect(before).toMatch(/gửi vào \d+/);
  rerender(<Wave rows={[...rows.slice(1), { ...rows[59], minute: rows[59].minute + 60 }]} />);
  expect(text()).toBe(before);
  rerender(<Wave rows={rows.slice(-15)} />);
  expect(text()).toMatch(/Trỏ hoặc chạm/);
  vi.restoreAllMocks();
});

test("live: chi phí một ảnh tính cả ảnh lỗi, tỉ lệ nhỏ không thành 0%", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply(live({ cost_usd_estimate: 0.01 }, { done: 10, failed: 90, rop: 1 })) });
  expect(await screen.findByText(/khoảng 0,1 cho 1.000 ảnh/)).toBeTruthy();
  expect([beside(0.496, 0.5), beside(0.5, 0.5), beside(0.06, 0.5), beside(0.9996)]).toEqual(["49,6%", "50%", "6%", "> 99%"]);
  expect([0, 0.002, 0.01, 0.995, 1].map(share)).toEqual(["0%", "< 1%", "1%", "> 99%", "100%"]);
});

test("live: nút tạm dừng tắt chuyển động lặp, thẻ theo phút có đủ số", async () => {
  open(<LivePage />, { "/orgs/o/live": () => reply(live()) });
  await screen.findByText("ảnh có dự đoán trong 15 phút");
  fireEvent.click(screen.getByRole("button", { name: "Tạm dừng chuyển động" }));
  expect(document.querySelector(".still .hotspot")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Bật chuyển động" }));
  expect(document.querySelector(".still")).toBeNull();
  fireEvent.mouseDown(screen.getByRole("tab", { name: "Theo phút" }), { button: 0 });
  expect((await screen.findAllByRole("cell")).slice(1, 7).map((c) => c.textContent)).toEqual(["5", "4", "1", "0", "0", "0"]);
});

test("live: số chạy tới đúng giá trị mới và không dao động khi số không đổi", async () => {
  const { container, rerender } = render(<Num value={10} />);
  expect(container.textContent).toBe("10");
  rerender(<Num value={1234} />);
  await waitFor(() => expect(container.textContent).toBe("1.234"), { timeout: 3000 });
  rerender(<Num value={1234} />);
  await new Promise((r) => setTimeout(r, 100));
  expect(container.textContent).toBe("1.234");
  rerender(<Num value={7} still />);
  expect(container.textContent).toBe("7");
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

test("ảnh: điểm chưa tới 100% không bị làm tròn thành 100%, ngưỡng đọc được bằng trình đọc màn hình", async () => {
  openImage({}, { "/images/i1/prediction": () => reply({ ...pred, probs: { ensemble: 0.9996 } }) });
  expect(await screen.findByRole("img", { name: "Điểm có ROP > 99%, chưa hiệu chỉnh, thang từ 0 tới 100%, ngưỡng 50%" })).toBeTruthy();
  expect(screen.getByText("> 99%")).toBeTruthy();
  expect(screen.queryByText("100%")).toBeNull();
});

test("ảnh: chưa có dự đoán thì không gọi API truy vết", async () => {
  const f = openImage({}, { "/images/i1/prediction": () => reply({ detail: "no_prediction" }, 404) });
  expect(await screen.findByText(/Cần có dự đoán trước khi truy vết/)).toBeTruthy();
  expect(f.mock.calls.some(([u]) => u.includes("/lineage"))).toBe(false);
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
  expect(await screen.findByText(/^Mới có 37 trên 100 ảnh/)).toBeTruthy();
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
  fireEvent.click(document.querySelectorAll("svg.plot .bar")[0]);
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
  const go = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); await vi.advanceTimersByTimeAsync(1); });          // thêm 1 ms để kết quả tới được component
  const client = newClient();
  const { result, rerender } = renderHook(({ path }) => usePoll<string>(path, 3), { initialProps: { path: "/a" }, wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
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
  const hidden = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  window.dispatchEvent(new Event("visibilitychange"));
  await go(9000);
  expect(f).toHaveBeenCalledTimes(3);
  hidden.mockRestore();
  window.dispatchEvent(new Event("visibilitychange"));
  await go(0);
  expect(f).toHaveBeenCalledTimes(4);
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

test("drift: đặc trưng đang báo đứng đầu, rồi tới đặc trưng vượt ngưỡng; thiếu số đo thì không ghi là dưới ngưỡng", async () => {
  const names = ["brightness", "blur_lapvar", "resolution"], w = win(0.1);
  open(<DriftPage />, { "/orgs/o/drift": () => reply(drifted({ closed: 1, alert: ["resolution"], features: Object.fromEntries(names.map((f) => [f, feature])),
    windows: [{ ...w, psi: { brightness: null, blur_lapvar: 1.7, resolution: 5 }, alert: ["resolution"], counts: Object.fromEntries(names.map((f) => [f, [40, 30, 30]])) }] })) });
  await screen.findByRole("heading", { name: "Đang có cảnh báo drift về cỡ ảnh" });
  expect(screen.getAllByRole("heading", { level: 2 }).slice(5).map((h) => h.textContent)).toEqual(["Cỡ ảnh", "Độ nét", "Độ sáng"]);
  const row = (n: string) => screen.getByRole("link", { name: n }).closest("li")!.textContent;
  expect(row("Cỡ ảnh")).toMatch(/Đang báo.*gấp 10 lần ngưỡng/);
  expect(row("Độ nét")).toMatch(/gấp 3,4 lần ngưỡng \(PSI 1,7, ngưỡng 0,5\)$/);
  expect(row("Độ sáng")).toMatch(/không đủ số đo$/);
  expect(screen.getByText(/Nên kiểm tra máy chụp và cách chụp/)).toBeTruthy();
  expect(screen.getByText(/trang này không đo dự đoán sai bao nhiêu/)).toBeTruthy();
  for (const a of screen.getAllByRole("link", { name: /^(Cỡ ảnh|Độ nét|Độ sáng)$/ })) expect(document.querySelector(a.getAttribute("href")!)).toBeTruthy();
});

test("ảnh: điều còn thiếu nằm đúng mắt xích, mã lạ nêu ở đầu, mắt xích đủ thì không bị đánh dấu thiếu", async () => {
  const lineage = { complete: false, problems: ["data_version_not_found", "ma_la"], prediction: { id: "p", created_at: null }, model: { id: "m:1" }, data_version: null, image: { sha256: "ab", source: "s", ingested_at: null, in_training_set: false } };
  openImage({ "/images/i1/lineage": () => reply(lineage) }, { "/images/i1/lineage": () => reply(lineage) });
  const step = async (n: RegExp) => (await screen.findByRole("heading", { level: 3, name: n })).closest("li")!.textContent;
  expect(await step(/^Dữ liệu huấn luyện: thiếu/)).toMatch(/Không có bản ghi của phiên bản dữ liệu/);
  expect(await step(/^Mô hình: đủ/)).toMatch(/m:1/);
  expect(await step(/^Ảnh gốc/)).toMatch(/Ảnh này không nằm trong tập huấn luyện/);
  expect(screen.getByText(/Chuỗi truy vết còn thiếu hoặc không khớp ở dữ liệu huấn luyện\./).textContent).toMatch(/ma_la/);
});

test("timeline: nút lượt trước và lượt sau đổi lượt, dừng ở hai đầu", async () => {
  open(<TimelinePage />, { "/orgs/o/patients": () => reply([{ case_id: "a", visits: 2, ga_weeks: 27 }]), "/cases/a/": () => reply({ ...timeline(visit("a", "Máy A")), visits: [visit("a", "Máy A"), visit("b", "Máy B")] }) });
  const go = (n: string) => screen.findByRole("button", { name: n }), stuck = async (n: string) => (await go(n)).getAttribute("aria-disabled");
  expect(await stuck("Xem lượt trước")).toBe("true");
  fireEvent.click(await go("Xem lượt trước"));
  expect(screen.getByText("Máy A")).toBeTruthy();
  fireEvent.click(await go("Xem lượt sau"));
  expect(screen.getByText("Máy B")).toBeTruthy();
  expect(await stuck("Xem lượt sau")).toBe("true");
  fireEvent.click(await go("Xem lượt sau"));
  expect(screen.getByText("Máy B")).toBeTruthy();
});

test("shared: trỏ vào bảng thì xem trước phần ε bị trừ; không đủ thì nói rõ; rời ra thì hết", async () => {
  const t = (id: string, epsilon: number) => ({ id, title: id, epsilon, needs_year: false, note: null });
  open(<SharedPage />, { "/stats/shared": () => reply({ epsilon_remaining: 0.5, epsilon_budget: 2, templates: [t("nhỏ", 0.3), t("lớn", 0.8)] }) });
  const row = (await screen.findByRole("heading", { name: "nhỏ" })).closest("li")!, spend = () => (document.querySelector(".spend") as HTMLElement).style.width;
  expect(spend()).toBe("0%");
  fireEvent.pointerEnter(row);
  expect(screen.getByText(/^Còn 0,2 ε sau bảng này/)).toBeTruthy();
  expect(spend()).toBe("15%");
  fireEvent.pointerLeave(row);
  expect(spend()).toBe("0%");
  const [, big] = screen.getAllByRole("button", { name: /Xem bảng/ });
  fireEvent.focus(big);
  expect(document.getElementById(big.getAttribute("aria-describedby")!)!.textContent).toMatch(/^Không đủ ε/);
  expect(spend()).toBe("0%");
  fireEvent.pointerEnter(row);
  fireEvent.pointerLeave(row);          // chuột đi qua hàng khác không xóa phần xem trước của hàng đang có tiêu điểm
  expect(screen.getByText(/^Không đủ ε cho bảng này/)).toBeTruthy();
});

test("drift: so với ngưỡng luôn là cửa sổ mới nhất, kể cả khi đang xem phân bố của cửa sổ cũ", async () => {
  open(<DriftPage />, { "/orgs/o/drift": () => reply(drifted({ closed: 12, windows: [win(0.9), win(0.2)] })) });
  fireEvent.change(await screen.findByRole("combobox"), { target: { value: "11" } });
  const card = screen.getByRole("heading", { name: "Đặc trưng nào lệch ở cửa sổ 12" }).closest("section")!;
  expect(card.textContent).toMatch(/không vượt ngưỡng \(PSI 0,2, ngưỡng 0,5\)/);
});

test("ảnh: điểm và ngưỡng lẻ không làm câu so sánh tự mâu thuẫn", async () => {
  for (const [ensemble, want] of [[0.422, "42,2%Điểm dưới ngưỡng 42,37%."], [0.4237, "42%Điểm từ ngưỡng 42,37% trở lên."], [0.9, "90%Điểm từ ngưỡng 42,37% trở lên."]] as const) {
    openImage({}, { "/images/i1/prediction": () => reply({ ...pred, probs: { ensemble }, threshold: 0.4237 }) });
    const said = await screen.findByText(/^Điểm (dưới|từ) ngưỡng/);
    expect(screen.getByText("điểm có ROP").previousElementSibling!.textContent! + said.textContent).toContain(want);
    expect(screen.getByText("Chưa hiệu chỉnh")).toBeTruthy();
    cleanup();
  }
});

test.each([["simulated_prediction", "Dự đoán"], ["input_checksum_unknown", "Dự đoán"], ["model_not_found", "Mô hình"], ["model_file_mismatch", "Mô hình"], ["preprocess_version_mismatch", "Mô hình"], ["training_code_unknown", "Mô hình"],
  ["data_version_mismatch", "Dữ liệu huấn luyện"], ["data_version_not_found", "Dữ liệu huấn luyện"], ["training_preprocess_mismatch", "Dữ liệu huấn luyện"], ["data_checksum_unknown", "Dữ liệu huấn luyện"], ["data_code_unknown", "Dữ liệu huấn luyện"]])("truy vết: %s nằm ở mắt xích %s", async (code, name) => {
  const lineage = { complete: false, problems: [code], prediction: { id: "p" }, model: null, data_version: null, image: { sha256: "ab", source: "s", ingested_at: null, in_training_set: null } };
  openImage({}, { "/images/i1/lineage": () => reply(lineage) });
  expect(await screen.findByRole("heading", { level: 3, name: `${name}: thiếu hoặc không khớp` })).toBeTruthy();
  expect(screen.getAllByRole("heading", { level: 3, name: /: đủ$/ })).toHaveLength(3);
  expect(screen.getByText(/Không xác định được ảnh có trong tập huấn luyện/)).toBeTruthy();
  expect(screen.queryByText(code)).toBeNull();
});

const nothing = { rows: [], names: {}, total: 0, page: 0, page_size: 50, actions: [], orgs: [] };
const card = (name: string) => screen.getByRole("link", { name }).closest("[data-slot=card]")!;

test("trang chính: chưa có gì để so drift thì không để trống chỗ của biểu đồ", async () => {
  for (const [body, chart] of [[{ watched: false }, false], [drifted({ closed: 0, windows: [] }), false], [drifted(), true]] as const) {
    open(<HomePage />, { "/orgs/o/drift": () => reply(body), "/admin/audit": () => reply(nothing) }, ["ORG_STATS_VIEW", "AUDIT_VIEW_ORG"]);
    const row = (await screen.findByText("Việc vừa ghi")).closest("[data-slot=card]")!.parentElement!;
    await waitFor(() => expect(row.children.length).toBe(chart ? 2 : 1));
    expect(row.className.includes("grid-cols-")).toBe(chart);
    cleanup();
  }
});

test("dòng thời gian: không rõ bệnh nhân hay chưa có mô hình thì thẻ nói vậy", async () => {
  open(<TimelinePage />, { "/orgs/o/patients": () => reply([{ case_id: "a", visits: 2, ga_weeks: 27 }]), "/cases/a/": () => reply({ ...timeline(visit("a", "Máy A")), patient_known: false }) });
  expect((await screen.findByRole("heading", { name: "Lượt khám" })).closest("section")!.textContent).toMatch(/không có mã bệnh nhân/);
  expect(screen.getByRole("heading", { name: "Lượt có dự đoán" }).closest("section")!.textContent).toMatch(/—chưa có mô hình đang dùng/);
});

test("trang chính: đỏ khi đang có cảnh báo, xanh lục khi đã kiểm và ổn, vàng khi chưa có gì để so", async () => {
  for (const [body, tone, said] of [[drifted(), "tile-kelp", /đang báo/], [drifted({ alert: ["brightness"] }), "tile-coral", /đang báo/], [{ watched: false }, "tile-sand", /chưa có số liệu/]] as const) {
    open(<HomePage />, { "/orgs/o/drift": () => reply(body), "/orgs/o/live": () => reply({ detail: "live_unavailable" }, 503) }, ["ORG_STATS_VIEW"]);
    await waitFor(() => expect(card("Drift ảnh đầu vào").textContent).toMatch(said));
    expect(card("Drift ảnh đầu vào").className.match(/tile-\w+/)?.[0]).toBe(tone);
    await waitFor(() => expect(card("Phát lại trực tiếp").textContent).toMatch(/Chưa đọc được/));
    expect(card("Phát lại trực tiếp").className).toContain("tile-ocean");
    expect(card("Phát lại trực tiếp").className).toContain("has-[a:focus-visible]:-outline-offset-4");          // viền ink vẽ ra ngoài thì chìm vào nền tối
    cleanup();
  }
});
