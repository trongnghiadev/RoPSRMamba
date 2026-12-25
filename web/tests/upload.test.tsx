import axe from "axe-core";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import "@/features/upload";
import { saveSession } from "@/lib/api";
import { check, MAX_BYTES, predictionLook, sendAll, sniff, stateLook, type Upload } from "@/lib/upload";
import { renderApp } from "./app";


const TECH = ["CASE_READ", "CASE_CREATE", "CASE_UPDATE", "IMAGE_UPLOAD", "IMAGE_VIEW", "RESULT_VIEW"];
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const jpeg = (n: number, name = `benh-nhan-${n}.jpg`) => new File([new Uint8Array([0xff, 0xd8, 0xff, n])], name);
const up = (o: Partial<Upload> = {}): Upload => ({ upload_id: "up_1", image_id: "i1", at: 1.7e9, state: "ready", reason: null, eye: null, case_code: null, existed: false, prediction: "done", thumb: "/files/a.webp", ...o });

type Call = { path: string; method: string; body: unknown; headers: Record<string, string> };
/** API giả: `list` là ảnh đã tải, `put` quyết định kết quả gửi của từng ảnh. */
function open({ list = () => [], put = () => reply({}), links, predict = () => reply({ images: 1 }), permissions = TECH }:
  { list?: () => Upload[] | Response; put?: (n: number) => Response | Promise<Response>; links?: () => Response; predict?: () => Response | Promise<Response>; permissions?: string[] } = {}) {
  saveSession({ userId: "u", token: "t" });
  const calls: Call[] = [];
  let puts = 0, made = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const path = url.replace(/^\/api/, ""), method = init.method ?? "GET";
    calls.push({ path, method, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body, headers: init.headers as Record<string, string> });
    if (path === "/me") return reply({ id: "u", name: "Nguyễn Văn An", org_id: "o", permissions });
    if (path === "/orgs/o/cases") return reply([{ _id: "case_a", case_code: "CA-A" }]);
    if (path === "/uploads/predict") return predict();
    if (path === "/uploads" && method === "POST") return links?.() ?? reply({ uploads: JSON.parse(init.body as string).files.map(() => ({ upload_id: `up_${++made}`, url: `/files/${made}`, headers: { "Content-Type": "image/jpeg", "x-amz-meta-org-id": "o" } })) });
    if (path === "/uploads") { const l = list(); return l instanceof Response ? l : reply(l); }
    if (method === "PUT") return put(++puts);
    return reply({ detail: "not_found" }, 404);
  }));
  renderApp();
  return calls;
}
const pick = async (...files: File[]) => fireEvent.change(await screen.findByLabelText("Tệp ảnh"), { target: { files } });
const confirm = () => fireEvent.click(screen.getByRole("checkbox"));
const sendButton = () => screen.getByRole("button", { name: /^Gửi \d+ ảnh$/ }) as HTMLButtonElement;
const clean = async () => expect((await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } })).violations.map((v) => v.id)).toEqual([]);

beforeEach(() => {
  history.replaceState(null, "", "/upload/");
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); sessionStorage.clear(); });

test("định dạng nhận theo nội dung, không theo đuôi tệp", async () => {
  expect(sniff(new Uint8Array([0xff, 0xd8, 0xff, 0]))).toBe("image/jpeg");
  expect(sniff(new Uint8Array([0x49, 0x49, 0x2a, 0]))).toBe("image/tiff");
  expect(sniff(new Uint8Array([0x89, 0x50, 0x4e]))).toBeNull();
  expect(await check(new File(["khong phai anh"], "a.jpg"))).toEqual({ problem: "Không phải ảnh JPG, PNG hay TIFF." });
  expect(await check(new File([], "a.jpg"))).toEqual({ problem: "Tệp trống." });
  expect(await check({ size: MAX_BYTES + 1 } as File)).toEqual({ problem: "Tệp lớn hơn 25 MB." });
  const abc = new File([new Uint8Array([0xff, 0xd8, 0xff])], "a");
  expect(await check(abc)).toMatchObject({ type: "image/jpeg", sha256: expect.stringMatching(/^[0-9a-f]{64}$/) });
});

test("xin đường dẫn từng đợt 10 ảnh, gửi tối đa 3 ảnh cùng lúc, đúng cặp", async () => {
  const rows = Array.from({ length: 23 }, (_, i) => i), asked: number[] = [], pairs: string[] = [];
  let now = 0, peak = 0;
  await sendAll(rows, async (p) => { expect(now).toBe(0); asked.push(p.length); return p.map((i) => ({ upload_id: `u${i}`, url: "", headers: {} })); },
    async (r, l) => { peak = Math.max(peak, ++now); await new Promise((k) => setTimeout(k, r % 3)); pairs.push(`${r}${l.upload_id}`); now--; }, new AbortController().signal);
  expect([asked, peak, pairs.length]).toEqual([[10, 10, 3], 3, 23]);
  expect(pairs.every((p) => { const [a, b] = p.split("u"); return a === b; })).toBe(true);
});

test("gửi ảnh: phải xác nhận trước, tên tệp không rời khỏi máy", async () => {
  const calls = open();
  await pick(jpeg(1), jpeg(2));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 2 ảnh"));
  expect(sendButton().disabled).toBe(true);
  expect(screen.getByText(/Đánh dấu vào ô xác nhận/)).toBeTruthy();
  await clean();
  fireEvent.change(screen.getByLabelText("Mắt trong ảnh benh-nhan-2.jpg"), { target: { value: "OS" } });
  await screen.findByRole("option", { name: "CA-A" });
  fireEvent.change(screen.getByLabelText(/Ca khám/), { target: { value: "case_a" } });
  confirm();
  fireEvent.click(sendButton());
  await screen.findByText(/Đã gửi 2 ảnh/);
  const ask = calls.find((c) => c.path === "/uploads" && c.method === "POST")!.body as { case_id: string; files: { eye: string | null; bytes: number }[] };
  expect(ask.case_id).toBe("case_a");
  expect((screen.getByLabelText(/Ca khám/) as HTMLSelectElement).value).toBe("");          // không gán nhầm ca cho lần gửi sau
  expect(ask.files.map((f) => [f.eye, f.bytes])).toEqual([[null, 4], ["OS", 4]]);
  const puts = calls.filter((c) => c.method === "PUT");
  expect(puts.map((c) => c.headers["x-amz-meta-org-id"])).toEqual(["o", "o"]);
  expect(puts.every((c) => !("Authorization" in c.headers))).toBe(true);
  expect(JSON.stringify(calls.map((c) => [c.path, c.headers, c.body instanceof File ? null : c.body]))).not.toContain("benh-nhan");
  expect(screen.queryByRole("region", { name: "Ảnh sắp gửi" })).toBeNull();
});

test("tệp hỏng và ảnh trùng không được gửi; bỏ bản đầu thì bản sau gửi được", async () => {
  const calls = open();
  await pick(jpeg(1, "a.jpg"), jpeg(1, "b.jpg"), new File(["chu"], "c.jpg"));
  expect(await screen.findByText(/Trùng với một ảnh khác/)).toBeTruthy();
  expect(screen.getByText(/Không phải ảnh JPG/)).toBeTruthy();
  expect(sendButton().textContent).toBe("Gửi 1 ảnh");
  fireEvent.click(screen.getByRole("button", { name: "Bỏ a.jpg" }));
  expect(screen.queryByText(/Trùng với/)).toBeNull();
  confirm();
  fireEvent.click(sendButton());
  await screen.findByText(/Đã gửi 1 ảnh/);
  expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1);
  expect(screen.getByText("c.jpg")).toBeTruthy();
});

test("một ảnh gửi hỏng thì còn trong danh sách và gửi lại được", async () => {
  open({ put: (n) => (n === 1 ? reply({}, 403) : reply({})) });
  await pick(jpeg(1), jpeg(2));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 2 ảnh"));
  confirm();
  fireEvent.click(sendButton());
  expect(await screen.findByText(/1 ảnh gửi không thành công/)).toBeTruthy();
  expect(screen.getByText("benh-nhan-1.jpg")).toBeTruthy();
  await clean();
  fireEvent.click(sendButton());
  expect(await screen.findByText(/Đã gửi 1 ảnh/)).toBeTruthy();
});

test("gửi xong nhanh thì bảng dưới đọc lại ngay, không chờ hết nhịp 30 giây", async () => {
  let sent = false;
  const calls = open({ put: () => { sent = true; return reply({}); }, list: () => (sent ? [up({ prediction: "none" })] : []) });
  await pick(jpeg(1));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  confirm();
  fireEvent.click(sendButton());
  expect(await screen.findByRole("region", { name: "Ảnh đã tải" })).toBeTruthy();
  await waitFor(() => expect(calls.filter((c) => c.path === "/uploads/predict")).toHaveLength(1));
});

test("ảnh gửi hỏng không hiện là đang xử lý ở bảng dưới", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"], shouldAdvanceTime: true, advanceTimeDelta: 100 });
  let made = false;
  open({ put: () => reply({}, 500), list: () => (made ? [up({ state: "waiting", prediction: null, thumb: null }), up({ upload_id: "up_9", image_id: "i9" })] : []) });
  await pick(jpeg(1));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  confirm();
  made = true;
  fireEvent.click(sendButton());
  await screen.findByText(/1 ảnh gửi không thành công/);
  await act(() => vi.advanceTimersByTimeAsync(31000));
  expect(await screen.findByRole("region", { name: "Ảnh đã tải" })).toBeTruthy();
  expect(screen.queryByText("Đang xử lý")).toBeNull();
  expect(screen.getByText(/Không có ảnh nào đang chờ/)).toBeTruthy();
});

test("đọc lại bảng không tải lại ảnh nhỏ khi đường dẫn còn hạn", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"], shouldAdvanceTime: true, advanceTimeDelta: 100 });
  let n = 0;
  open({ list: () => [up({ prediction: "running", thumb: `/files/${++n}.webp` })] });
  const src = async () => (await screen.findByRole("region", { name: "Ảnh đã tải" })).querySelector("img")!.getAttribute("src");
  const first = await src();
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(n).toBeGreaterThan(2);
  expect(await src()).toBe(first);
  for (let i = 0; i < 82; i++) await act(() => vi.advanceTimersByTimeAsync(3000));          // từng nhịp một như khi chạy thật
  expect(await src()).not.toBe(first);
});

test("không xin được đường dẫn thì giữ nguyên danh sách và nói lý do", async () => {
  const calls = open({ links: () => reply({ detail: "storage_unavailable" }, 503) });
  await pick(jpeg(1));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  confirm();
  fireEvent.click(sendButton());
  expect(await screen.findByText(/Kho tệp chưa bật/)).toBeTruthy();
  expect(sendButton().disabled).toBe(false);
  expect(calls.some((c) => c.method === "PUT")).toBe(false);
});

test("thêm ảnh sau khi đã xác nhận thì phải xác nhận lại", async () => {
  open();
  await pick(jpeg(1));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  confirm();
  expect(sendButton().disabled).toBe(false);
  await pick(jpeg(2));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 2 ảnh"));
  expect(sendButton().disabled).toBe(true);
});

test("đang gửi thì báo tiến độ và khóa thao tác", async () => {
  let finish = (_: Response) => {};
  open({ put: () => new Promise<Response>((r) => { finish = r; }) });
  await pick(jpeg(1));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  confirm();
  fireEvent.click(sendButton());
  expect(await screen.findByText(/Đã gửi 0 trên 1 ảnh/)).toBeTruthy();
  await screen.findByRole("cell", { name: "Đang gửi…" });
  expect((screen.getByRole("button", { name: /Bỏ/ }) as HTMLButtonElement).disabled).toBe(true);
  const leave = new Event("beforeunload", { cancelable: true });
  dispatchEvent(leave);
  expect(leave.defaultPrevented).toBe(true);
  await act(async () => finish(reply({})));
  await screen.findByText(/Đã gửi 1 ảnh/);
});

test("ảnh mới nhận được xin dự đoán đúng một lần", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"], shouldAdvanceTime: true, advanceTimeDelta: 100 });
  let state: Upload["prediction"] = "none";
  const calls = open({ list: () => [up({ prediction: state }), up({ upload_id: "up_2", image_id: "i2" })] });
  const asked = () => calls.filter((c) => c.path === "/uploads/predict");
  await waitFor(() => expect(asked()).toHaveLength(1));
  expect(asked()[0].body).toEqual({ upload_ids: ["up_1"] });
  await act(() => vi.advanceTimersByTimeAsync(3200));
  expect(asked()).toHaveLength(1);
  state = "running";
  await act(() => vi.advanceTimersByTimeAsync(31000));
  expect(await screen.findByText("1 ảnh đang được xử lý.")).toBeTruthy();
  state = "done";
  await act(() => vi.advanceTimersByTimeAsync(3200));
  expect(await screen.findByText(/Không có ảnh nào đang chờ/)).toBeTruthy();
  expect(asked()).toHaveLength(1);
});

test("nhiều ảnh chờ dự đoán được xin từng 20 ảnh; đổi mô hình thì xin lại", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"], shouldAdvanceTime: true, advanceTimeDelta: 100 });
  let state: Upload["prediction"] = "none";
  const calls = open({ list: () => Array.from({ length: 45 }, (_, i) => up({ upload_id: `up_${i}`, image_id: `i${i}`, prediction: state })) });
  const sizes = () => calls.filter((c) => c.path === "/uploads/predict").map((c) => (c.body as { upload_ids: string[] }).upload_ids.length);
  await waitFor(() => expect(sizes()).toEqual([20, 20, 5]));
  state = "done";
  await act(() => vi.advanceTimersByTimeAsync(31000));
  state = "none";
  await act(() => vi.advanceTimersByTimeAsync(31000));
  await waitFor(() => expect(sizes()).toHaveLength(6));
});

test("ảnh lỗi trước vẫn chạy lại được khi có ảnh mới; nút Chạy lại ở từng dòng", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"], shouldAdvanceTime: true, advanceTimeDelta: 100 });
  let ok = false, more = false;
  const calls = open({ list: () => [up({ prediction: "none" }), ...(more ? [up({ upload_id: "up_2", image_id: "i2", prediction: "none" }), up({ upload_id: "up_3", image_id: "i3", prediction: "failed" })] : [])],
    predict: () => (ok ? reply({ images: 1 }) : reply({}, 503)) });
  await screen.findByRole("button", { name: "Chạy dự đoán lại" });
  ok = more = true;
  await act(() => vi.advanceTimersByTimeAsync(31000));
  const last = () => calls.filter((c) => c.path === "/uploads/predict").at(-1)!.body;
  await waitFor(() => expect(last()).toEqual({ upload_ids: ["up_2"] }));
  fireEvent.click(screen.getByRole("button", { name: "Chạy dự đoán lại" }));
  await waitFor(() => expect(last()).toEqual({ upload_ids: ["up_1"] }));
  fireEvent.click(await screen.findByRole("button", { name: /Chạy lại dự đoán cho ảnh/ }));
  await waitFor(() => expect(last()).toEqual({ upload_ids: ["up_3"] }));
});

test("xin dự đoán xong thì đọc lại bảng ngay", async () => {
  let state: Upload["prediction"] = "none";
  open({ list: () => [up({ prediction: state })], predict: async () => { await new Promise((r) => setTimeout(r, 300)); state = "running"; return reply({ images: 1 }); } });
  expect(await screen.findByText("Đang chạy", {}, { timeout: 1500 })).toBeTruthy();
});

test("chưa kiểm tra xong tệp thì chưa xác nhận được; bỏ tệp giữa chừng không giữ lại ảnh xem trước", async () => {
  let read = (_: ArrayBuffer) => {};
  const slow = jpeg(1);
  slow.arrayBuffer = () => new Promise((r) => { read = r; });
  open();
  await pick(slow);
  const box = await screen.findByRole("checkbox") as HTMLInputElement;
  expect(box.disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: /^Bỏ / }));
  await act(async () => { read(new Uint8Array([0xff, 0xd8, 0xff]).buffer); await new Promise((r) => setTimeout(r, 50)); });
  expect(URL.createObjectURL).not.toHaveBeenCalled();
});

test("ảnh xem trước: không tạo cho TIFF, giải phóng sau khi gửi và khi rời trang", async () => {
  open();
  await pick(new File([new Uint8Array([0x49, 0x49, 0x2a, 0])], "a.tif"));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  expect(URL.createObjectURL).not.toHaveBeenCalled();
  await pick(jpeg(1));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 2 ảnh"));
  confirm();
  fireEvent.click(sendButton());
  await screen.findByText(/Đã gửi 2 ảnh/);
  expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
  await pick(jpeg(2));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 1 ảnh"));
  cleanup();
  expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2);
});

test("mỗi lần tối đa 100 ảnh", async () => {
  open();
  await pick(...Array.from({ length: 103 }, (_, i) => jpeg(i)));
  expect(await screen.findByText(/3 tệp cuối chưa được thêm/)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^Bỏ / })).toHaveLength(100);
});

test("rời trang thì dừng gửi", async () => {
  const calls = open({ put: () => new Promise<Response>(() => {}) });
  await pick(...Array.from({ length: 5 }, (_, i) => jpeg(i)));
  await waitFor(() => expect(sendButton().textContent).toBe("Gửi 5 ảnh"));
  confirm();
  fireEvent.click(sendButton());
  await waitFor(() => expect(calls.filter((c) => c.method === "PUT")).toHaveLength(3));
  const signals = vi.mocked(fetch).mock.calls.filter(([, i]) => i?.method === "PUT").map(([, i]) => i!.signal!);
  cleanup();
  expect(signals.every((s) => s.aborted)).toBe(true);
});

test("xin dự đoán bị lỗi thì báo và chờ người dùng bấm", async () => {
  let ok = false;
  const calls = open({ list: () => [up({ prediction: "none" })], predict: () => (ok ? reply({ images: 1 }) : reply({ detail: "queue_unavailable" }, 503)) });
  const again = await screen.findByRole("button", { name: "Chạy dự đoán lại" });
  ok = true;
  fireEvent.click(again);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Chạy dự đoán lại" })).toBeNull());
  expect(calls.filter((c) => c.path === "/uploads/predict")).toHaveLength(2);
});

test("lọc bảng theo tình trạng: số trên thẻ khớp số dòng, nhóm trống thì nói rõ", async () => {
  open({ list: () => [up({ prediction: "running" }), up({ state: "rejected", reason: "damaged", prediction: null }), up({}), up({ prediction: "failed" })].map((u, i) => ({ ...u, upload_id: `up_${i}`, image_id: `i${i}` })) });
  const table = () => screen.queryByRole("region", { name: "Ảnh đã tải" }), rows = () => table()!.querySelectorAll("tbody tr").length;
  await screen.findByRole("region", { name: "Ảnh đã tải" });
  expect(rows()).toBe(4);
  for (const [name, n] of [["Đang chờ", 1], ["Cần xem lại", 2], ["Đã xong", 1], ["Tất cả", 4]] as const) {
    if (name !== "Tất cả") expect(screen.getByRole("heading", { name }).closest("section")!.querySelector(".value")!.textContent).toBe(String(n));
    fireEvent.click(screen.getByRole("button", { name }));
    expect(rows()).toBe(n);
  }
  await clean();
  cleanup();
  open({ list: () => [up({})] });
  fireEvent.click(await screen.findByRole("button", { name: "Cần xem lại" }));
  expect(screen.getByText("Không có ảnh nào trong nhóm này.")).toBeTruthy();
  expect(table()).toBeNull();
});

test("mỗi trạng thái nói rõ và không lộ kết quả ROP", async () => {
  const list = [up({ state: "waiting", prediction: null, thumb: null }), up({ state: "lost", prediction: null }), up({ state: "rejected", reason: "damaged", prediction: null }),
    up({ state: "excluded", prediction: null }), up({ state: "not_added", prediction: null }), up({ existed: true, prediction: "failed" }), up({ prediction: "unavailable" })].map((u, i) => ({ ...u, upload_id: `up_${i}` }));
  open({ list: () => list });
  const table = await screen.findByRole("region", { name: "Ảnh đã tải" });
  for (const t of [/Đang xử lý/, /Sau 15 phút/, /Ảnh bị hỏng/, /bị loại/, /Không thêm được ảnh vào đơn vị/, /đã có từ trước/, /Bị lỗi/, /Chưa có mô hình/]) expect(within(table).getByText(t)).toBeTruthy();
  expect(within(table).getAllByRole("link", { name: "Xem ảnh" })).toHaveLength(2);          // chỉ ảnh dùng được
  expect(table.textContent).not.toMatch(/ROP|đơn vị khác/);
  await clean();
  const every: Upload["state"][] = ["waiting", "lost", "rejected", "ready", "excluded", "not_added"];
  expect(every.every((s) => stateLook(up({ state: s })).text)).toBe(true);
  expect(predictionLook(up({ prediction: null }))).toBeNull();
});

test("trống, lỗi, không có quyền", async () => {
  open();
  expect(await screen.findByText(/Bạn chưa tải ảnh nào/)).toBeTruthy();
  await clean();
  cleanup();
  open({ list: () => reply({}, 500) });
  expect((await screen.findByRole("alert")).textContent).toMatch(/API không trả lời được/);
  expect(screen.getByRole("button", { name: "Chọn ảnh" })).toBeTruthy();                    // vẫn chọn ảnh được
  cleanup();
  open({ permissions: ["CASE_READ"] });
  expect(await screen.findByText(/không có quyền xem trang này/)).toBeTruthy();
  cleanup();
  const calls = open({ permissions: ["IMAGE_UPLOAD"], list: () => [up({ thumb: null })] });
  await screen.findByRole("region", { name: "Ảnh đã tải" });
  expect(screen.queryByRole("link", { name: "Xem ảnh" })).toBeNull();
  expect(calls.some((c) => c.path.includes("/cases"))).toBe(false);
});
