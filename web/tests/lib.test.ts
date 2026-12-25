import { against, headline, times, shares, status } from "@/lib/drift";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError, loadSession, message, request, saveSession } from "@/lib/api";
import { day, initials, ticks } from "@/lib/format";
import { nameOf, withId } from "@/lib/admin";
import { delay } from "@/lib/live";
import { type Cell, describe as text, grid, shade } from "@/lib/shared";
import { landing, signInFrom } from "@/lib/pages";
import { labelText, positions, ropScore, rowOf, type Label, type Timeline, type Visit } from "@/lib/timeline";

const L = (o: Partial<Label> = {}): Label => ({ rop: false, max_stage: null, aggressive_rop: null, plus_status: null, treated: null, ...o });
const V = (o: Partial<Label> = {}, images: (number | null)[] = [0]) => ({ label: L(o), images: images.map((rop_binary) => ({ rop_binary })) }) as unknown as Visit;
const T = (axis: Timeline["axis"], at: (number | string)[]) => ({ axis, visits: at.map((x) => ({ pma_weeks: axis === "pma" ? x : null, exam_date: axis === "pma" ? "2020-01-01" : x })) }) as unknown as Timeline;

test("chưa rõ khác với không ROP", () => {
  expect(rowOf(V())).toBe(6);
  expect(rowOf(V({ rop: null }))).toBe(7);
  expect(rowOf(V({ rop: true, max_stage: 3 }))).toBe(2);
  expect(rowOf(V({ rop: true, max_stage: 0 }))).toBe(5);
  expect(labelText(V({ rop: null, treated: true }))).toBe("Chưa rõ, đã điều trị");
  expect(rowOf(V({ treated: true }, [0, null]))).toBe(7);
  expect(labelText(V({ treated: true }, [0, null]))).toBe("Không ROP ở ảnh có nhãn, còn ảnh chưa rõ, đã điều trị");
  expect(labelText(V({ rop: true, aggressive_rop: true }))).toBe("Có ROP, không rõ giai đoạn, thể hung hãn");
});

test("vị trí theo trục thật, tách lượt trùng, trục giả lập chỉ giữ thứ tự", () => {
  expect(positions(T("pma", [30, 32, 40]))).toEqual([0, 0.2, 1]);
  const same = positions(T("pma", [30, 30, 40]));
  expect(same[1]).toBeGreaterThan(0.03);
  const late = positions(T("pma", [30, 40, 40]));
  expect(Math.max(...late)).toBeLessThanOrEqual(1);
  expect(late[2]).toBeGreaterThan(late[1]);
  expect(positions(T(null, ["2020-01-01", "2024-01-01", "2024-01-02"]))).toEqual([0, 0.5, 1]);
  expect(positions(T("pma", [30]))).toEqual([0.5]);
  expect(positions(T("pma", [30, 30]))).toEqual([0, 1]);
});

test("ô ẩn không bị đọc thành số 0", () => {
  const cells: Cell[] = [{ a: "1", b: "x", hidden: true }, { a: "1", b: "y", hidden: false, patients: 40, rop_rate: 0.75, rate_margin_95: 0.1 }];
  expect(text(cells[0], 6)).toMatch(/Ẩn/);
  expect(text(cells[1], 6)).toBe("75% ± 10 điểm phần trăm có ROP, trong 40 ± 6 bệnh nhân");
  expect([shade(undefined, 1), shade(0, 1), shade(1, 1)]).toEqual([0, 1, 6]);
  const g = grid(cells, "a", "b");
  expect([g.rows, g.cols, g.cell("1", "y").patients]).toEqual([["1"], ["x", "y"], 40]);
});

test("định dạng", () => {
  expect(day("2022-03-01T00:00:00")).toBe("01/03/2022");
  expect(ticks(0)).toEqual([0, 1]);
  expect(ticks(3)).toEqual([0, 1, 2, 3]);
  expect(ticks(203).at(-1)).toBeGreaterThanOrEqual(203);
  expect([delay(null, 0), delay(null, 2), delay(13, 0), delay(90, 0)]).toEqual(["—", "> 10 phút", "≤ 13 giây", "≤ 1,5 phút"]);
});

const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

beforeEach(() => saveSession({ userId: "u", token: "old" }));
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

test("token hết hạn: xin lại một lần rồi gọi lại", async () => {
  const f = vi.fn().mockResolvedValueOnce(reply(401, { detail: "invalid_token" })).mockResolvedValueOnce(reply(200, { token: "new" })).mockResolvedValueOnce(reply(200, { ok: 1 }));
  vi.stubGlobal("fetch", f);
  expect(await request("/x")).toEqual({ ok: 1 });
  expect(f.mock.calls[2][1].headers.Authorization).toBe("Bearer new");
});

test("vẫn 401 thì dừng, không lặp; lỗi khác không xin token", async () => {
  const f = vi.fn().mockImplementation((u: string) => Promise.resolve(u.endsWith("/dev/login") ? reply(200, { token: "n" }) : reply(401, { detail: "perm_stale" })));
  vi.stubGlobal("fetch", f);
  await expect(request("/x")).rejects.toMatchObject({ status: 401 });
  expect(f).toHaveBeenCalledTimes(3);
  const g = vi.fn().mockResolvedValue(reply(403, { detail: "missing_permission" }));
  vi.stubGlobal("fetch", g);
  await expect(request("/x")).rejects.toMatchObject({ code: "missing_permission" });
  expect(g).toHaveBeenCalledTimes(1);
});

test("đổi người trong lúc xin lại token: không ghi đè phiên mới", async () => {
  let give!: (r: Response) => void;
  vi.stubGlobal("fetch", vi.fn((u: string) => u.endsWith("/dev/login") ? new Promise<Response>((r) => { give = r; }) : Promise.resolve(reply(401, { detail: "invalid_token" }))));
  const old = request("/x");
  await vi.waitFor(() => expect(give).toBeTypeOf("function"));
  saveSession({ userId: "b", token: "tb" });
  give(reply(200, { token: "ta" }));
  await expect(old).rejects.toMatchObject({ code: "signed_out" });
  expect(loadSession()).toEqual({ userId: "b", token: "tb" });
});

test("nhiều yêu cầu cùng hết hạn chỉ xin token một lần; tài khoản bị khóa báo đúng", async () => {
  const f = vi.fn((u: string, o: RequestInit) => Promise.resolve(u.endsWith("/dev/login") ? reply(200, { token: "new" })
    : (o.headers as Record<string, string>).Authorization === "Bearer new" ? reply(200, 1) : reply(401, { detail: "invalid_token" })));
  vi.stubGlobal("fetch", f);
  expect(await Promise.all([request("/a"), request("/b"), request("/c")])).toEqual([1, 1, 1]);
  expect(f.mock.calls.filter(([u]) => u.endsWith("/dev/login"))).toHaveLength(1);
  saveSession({ userId: "u", token: "old" });
  vi.stubGlobal("fetch", (u: string) => Promise.resolve(u.endsWith("/dev/login") ? reply(404, { detail: "not_found" }) : reply(401, { detail: "invalid_token" })));
  await expect(request("/x")).rejects.toMatchObject({ status: 401, code: "user_disabled" });
});

test("thông báo lỗi", () => {
  expect(message(new ApiError(429, "privacy_budget_exhausted"))).toMatch(/Ngân sách/);
  expect(message(new ApiError(500, "http_500"))).toMatch(/API không trả lời được/);
});

test("điểm có ROP của ảnh dự đoán không ROP là phần bù", () => {
  expect(ropScore({ pred: "rop", confidence: 0.9 })).toBe(0.9);
  expect(ropScore({ pred: "no_rop", confidence: 0.9 })).toBeCloseTo(0.1);
  expect(ropScore({ pred: null, confidence: null })).toBeNull();
});

test("drift: gộp cỡ ảnh ít lệch, luôn giữ cỡ hiếm hoặc mới, tổng không đổi", () => {
  const names = [...Array.from({ length: 10 }, (_, i) => `${i}x${i}`), "khác"];
  const r = shares({ names, counts: [...Array(10).fill(10), 0], threshold: 1 }, [50, ...Array(9).fill(0), 50]);
  expect(r.length).toBe(8);
  expect(r[0]).toEqual({ name: "0 × 0", now: 0.5, train: 0.1 });
  expect([r[6].name, r[7]]).toEqual(["4 cỡ còn lại", { name: "Cỡ hiếm hoặc mới", now: 0.5, train: 0 }]);
  expect(r.reduce((s, x) => s + x.now, 0)).toBeCloseTo(1);
  expect(r.reduce((s, x) => s + x.train, 0)).toBeCloseTo(1);
  expect(shares({ edges: [1], counts: [1, 1], threshold: 1 }, [0, 0])).toEqual([]);
});

test("drift: chỉ nói không có cảnh báo khi cửa sổ mới nhất đo đủ và dưới ngưỡng", () => {
  const d = (psi: number | null, alert: string[] = [], now = 60) => status({ watched: true, window: 100, consecutive: 2, images: 0, since: null, last: 0, closed: 1, alert,
    features: { brightness: { edges: [1], counts: [1, 1], threshold: 0.5 } }, windows: [{ from: 0, to: 0, psi: { brightness: psi }, alert, counts: {} }] }, now);
  expect([d(0.5).kind, d(0.6).kind, d(null).kind, d(0.1, ["brightness"]).kind]).toEqual(["success", "neutral", "neutral", "warning"]);
  expect(d(0.6).text).toMatch(/vượt ngưỡng về độ sáng/);
  expect(d(null).text).toMatch(/quá ít số đo/);
  expect(d(0.1, [], 8 * 86400)).toMatchObject({ kind: "neutral", text: expect.stringMatching(/^8 ngày qua không có ảnh nào được so/) });
  expect(d(0.1, ["brightness"], 8 * 86400)).toMatchObject({ kind: "warning", text: expect.stringMatching(/8 ngày qua/) });
  expect(status({ watched: true, window: 100, consecutive: 2, images: 3, since: 0, last: 0, closed: 1, alert: [], features: {}, windows: [] }, 60).text).toMatch(/Không còn lịch sử/);
  expect(headline("Đang báo về cỡ ảnh: ảnh mới khác.")).toEqual(["Đang báo về cỡ ảnh", "Ảnh mới khác."]);
  expect(headline("Không có cảnh báo, xong lúc 14:05 25/12/2026.")).toEqual(["Không có cảnh báo, xong lúc 14:05 25/12/2026", ""]);
  expect([times(0.5, 0.5), times(0.6, 0.5), times(1.7, 0.5), times(13.29, 0.2)]).toEqual(["không vượt ngưỡng", "vượt ngưỡng", "gấp 3,4 lần ngưỡng", "gấp 66 lần ngưỡng"]);
  expect(against(0.503, 0.5)).toEqual(["0,503", "0,5"]);
  expect(against(1.234, 0.5)).toEqual(["1,23", "0,5"]);
});

test("vạch chia nhỏ hơn 1 chỉ khi được phép", () => {
  expect(ticks(0.4, 4, 0)).toHaveLength(5);
  expect(ticks(2)).toEqual([0, 1, 2]);
});

test("hai chữ đại diện của tài khoản", () => {
  expect(["usr_qt_ostrava", "u1", "đỗ an", "x"].map(initials)).toEqual(["qo", "u1", "đa", "x"]);
});

test("sau khi đăng nhập chỉ tới trang của web này mà tài khoản mở được", () => {
  const can = ["ORG_STATS_VIEW", "IMAGE_VIEW", "RESULT_VIEW"];
  for (const [wanted, to] of [["/live/", "/live/"], ["/live", "/live/"], ["/image/?id=a&x=1", "/image/?id=a&x=1"], ["/shared/", "/"], [undefined, "/"], ["/", "/"], ["/sign-in/", "/"], ["https://evil.example/live/", "/"], ["//evil.example", "/"], ["/\\evil.example", "/"], ["javascript:alert(1)", "/"]] as const) expect(landing(wanted, can)).toBe(to);
  expect([signInFrom("/"), signInFrom("/sign-in/?redirect=%2Flive%2F"), signInFrom("/image/?id=a&x=1")]).toEqual(["/sign-in/", "/sign-in/?redirect=%2Flive%2F", "/sign-in/?redirect=%2Fimage%2F%3Fid%3Da%26x%3D1"]);
});

test("gọi người bằng tên, trùng tên thì kèm mã, không có tên thì dùng mã", () => {
  const names = { a: "Lê Châu", b: "Lê Châu", c: "Vũ Hà" };
  expect(["a", "b", "c", "x", null].map((id) => nameOf(names, id))).toEqual(["Lê Châu (a)", "Lê Châu (b)", "Vũ Hà", "x", null]);
  expect([withId(names, "c"), withId(names, "x")]).toEqual(["Vũ Hà (c)", "x"]);
});
