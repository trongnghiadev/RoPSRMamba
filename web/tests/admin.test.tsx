import { readFileSync } from "node:fs";
import axe from "axe-core";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
import { alarm, verdict } from "@/components/Card";
import { RopShape } from "@/components/Common";
import { Daily } from "@/features/admin/Jobs";
import { CHECKS, rightsOf } from "@/lib/admin";
import { saveSession } from "@/lib/api";
import { allowed, PAGES } from "@/lib/pages";
import { codeOf, full, layout, outcome, type Run, runNames, type Step, STEPS, stepName, took } from "@/lib/pipeline";
import { ADMIN, ADMIN_API, ADMIN_PERMISSIONS } from "./admin-data";
import { renderApp } from "./app";

type Call = { method: string; path: string; body: unknown };
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
let calls: Call[] = [];

function open(path: string, answer?: (c: Call) => unknown | Response, permissions = ADMIN_PERMISSIONS) {
  history.replaceState(null, "", path);
  saveSession({ userId: "u1", token: "t" });
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    if (c.path === "/me") return reply({ id: "u1", name: "Nguyễn Văn An", org_id: null, permissions });
    calls.push(c);
    const special = await answer?.(c);
    if (special !== undefined) return special instanceof Response ? special : reply(special);
    const hit = Object.keys(ADMIN_API).find((k) => c.path === k || c.path.startsWith(`${k}?`));
    return hit ? reply(ADMIN_API[hit]) : reply({ detail: "not_found" }, 404);
  }));
  renderApp();
}

async function clean() {
  const r = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html.slice(0, 160)).join(" | ")}`)).toEqual([]);
}
const changes = () => calls.filter((c) => c.method !== "GET");
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const dialog = () => screen.findByRole("alertdialog");

beforeEach(() => sessionStorage.clear());
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test("mục A|B trong quyền của trang: có một là được, không có thì không", () => {
  expect(allowed(["A|B"], ["B"])).toBe(true);
  expect(allowed(["A|B", "C"], ["B"])).toBe(false);
  expect(allowed(["AB"], ["A", "B"])).toBe(false);
});

test("trang quản trị nào cũng chặn người không có quyền và không gọi API", async () => {
  for (const p of PAGES.filter((x) => x.href.startsWith("/admin/"))) {
    open(p.href, undefined, ["CASE_READ", "IMAGE_VIEW"]);
    await screen.findByText(/không có quyền xem trang này/);
    expect(calls).toEqual([]);
    cleanup();
  }
});

test("trang quản trị nào cũng đọc được bằng trình đọc màn hình", async () => {
  for (const [path, text] of [["/admin/system/", "MongoDB"], ["/admin/jobs/", "Job gần đây"], ["/admin/data/", "Ảnh theo nguồn"], ["/admin/pipeline/", "Từng bước của lần chạy"], ["/admin/models/", "Các mô hình đã đăng ký"], ["/admin/users/", "4 tài khoản"], ["/admin/users/?id=ktv", "Vai trò"],
    ["/admin/orgs/", "o"], ["/admin/orgs/?id=o", "Tính năng"], ["/admin/security/", "Các điều đã kiểm"], ["/admin/audit/", "Việc đã ghi"]]) {
    open(path);
    await screen.findAllByText(text);
    await clean();
    cleanup();
  }
}, 30_000);

test("đọc lỗi thì nói lỗi, không hiện số 0", async () => {
  open("/admin/jobs/", () => reply({}, 500));
  await waitFor(() => expect(document.querySelector("[data-slot=alert]")).toBeTruthy());
  expect(screen.queryByText("Tổng số job")).toBeNull();
});

test("hạ tầng: phần hỏng và phần chưa bật không hiện số", async () => {
  open("/admin/system/");
  const card = async (name: string) => (await screen.findByRole("heading", { name })).closest("section")!.textContent;
  expect(await card("Redis")).toMatch(/^Redis—.*Không trả lời$/);
  expect(await card("Hàng đợi")).toMatch(/^Hàng đợi—.*Chưa bật$/);
  expect(await card("Mô hình đang dùng")).toMatch(/Bản giả lập$/);
  expect(screen.getByText("Không đọc được vì Redis không trả lời.")).toBeTruthy();
});

test("job: chỉ job làm được mới có nút; hỏi lại rồi mới hủy; lỗi thì hộp vẫn mở và nói lý do", async () => {
  let refuse = true;
  open("/admin/jobs/", (c) => (c.method === "POST" ? (refuse ? reply({ detail: "job_changed" }, 409) : { id: "j3" }) : undefined));
  await screen.findByRole("region", { name: "Job gần đây" });
  expect(screen.getAllByRole("button", { name: /^(Hủy|Chạy lại) job/ })).toHaveLength(2);
  expect(screen.getByText("quá thời gian")).toBeTruthy();
  fireEvent.click(button(/^Hủy job/));
  const box = await dialog();
  await clean();
  expect(changes()).toEqual([]);
  fireEvent.click(within(box).getByRole("button", { name: "Hủy job" }));
  await within(box).findByText(/Job đã chuyển sang trạng thái khác/);
  refuse = false;
  fireEvent.click(within(box).getByRole("button", { name: "Hủy job" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  expect(changes().map((c) => c.path)).toEqual(["/admin/jobs/j3/cancel", "/admin/jobs/j3/cancel"]);
  await waitFor(() => expect(document.activeElement?.id).toBe("main"));
});

const again = () => window.dispatchEvent(new Event("visibilitychange"));

test("số mới về lúc hộp đang hỏi: vẫn làm đúng việc đã hỏi, với phiên bản đã thấy", async () => {
  let turned = false;
  const jobs = () => ({ ...ADMIN.jobs, recent: ADMIN.jobs.recent.map((j) => (j.id === "j3" && turned ? { ...j, status: "failed", can: "retry" } : j)) });
  open("/admin/jobs/", (c) => (c.method === "POST" ? reply({ detail: "job_changed" }, 409) : jobs()));
  fireEvent.click(await screen.findByRole("button", { name: /^Hủy job/ }));
  let box = await dialog();
  turned = true;
  again();
  await waitFor(() => expect(screen.getAllByRole("button", { name: /^Chạy lại job/, hidden: true })).toHaveLength(2));
  expect(box.textContent).toMatch(/Hủy job này\?/);
  fireEvent.click(within(box).getByRole("button", { name: "Hủy job" }));
  await within(box).findByText(/Job đã chuyển sang trạng thái khác/);
  expect(changes().map((c) => c.path)).toEqual(["/admin/jobs/j3/cancel"]);
  cleanup();

  for (const [path, list, patch, ask, body] of [
    ["/admin/users/?id=ktv", "users", { perm_version: 2, status: "disabled" }, "Khóa tài khoản", { perm_version: 1, status: "disabled" }],
    ["/admin/orgs/?id=o", "orgs", { version: 6, status: "locked" }, "Khóa đơn vị", { version: 5.5, status: "locked" }]] as const) {
    turned = false;
    const data = ADMIN[list] as unknown as Record<string, { id: string }[]>;
    open(path, (c) => (c.method === "PATCH" ? reply({ detail: "concurrent_change" }, 409) : { ...data, [list]: data[list].map((x) => (turned && (x.id === "ktv" || list === "orgs") ? { ...x, ...patch } : x)) }));
    fireEvent.click(await screen.findByRole("button", { name: ask }));
    box = await dialog();
    turned = true;
    again();
    await waitFor(() => expect(screen.getByRole("button", { name: /^Mở/, hidden: true })).toBeTruthy());
    fireEvent.click(within(box).getByRole("button", { name: ask }));
    await within(box).findByText(/Vừa có người khác sửa/);
    expect(changes().map((c) => c.body)).toEqual([body]);
    cleanup();
  }
});

test("vừa lưu xong thì khóa phần sửa tới khi đọc được số mới", async () => {
  let version = 1, slow = false;
  let let_go = () => {};
  const held = () => new Promise<void>((r) => { let_go = r; });
  open("/admin/users/?id=ktv", (c) => {
    if (c.method === "PATCH") { slow = true; return { id: "ktv", perm_version: (version = 2) }; }
    if (c.path !== "/admin/users") return undefined;
    const body = { ...ADMIN.users, users: ADMIN.users.users.map((u) => (u.id === "ktv" && version === 2 ? { ...u, perm_version: 2, roles: ["technician", "doctor"] } : u)) };
    return slow ? held().then(() => body) : body;
  });
  fireEvent.click(await screen.findByRole("checkbox", { name: /Bác sĩ/i }));
  fireEvent.click(button("Xem lại và lưu"));
  fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu thay đổi" }));
  await screen.findByText("Đã lưu, đang đọc lại…");
  expect(screen.getAllByRole("checkbox").every((c) => c.matches(":disabled"))).toBe(true);
  expect(screen.getAllByRole("combobox").every((c) => c.matches(":disabled"))).toBe(true);
  let_go();
  await screen.findByText("Đã lưu.");
  expect(screen.getByRole("checkbox", { name: /Bác sĩ/i }).matches(":disabled")).toBe(false);
});

test("đơn vị: người khác vừa sửa thì giữ phần đang sửa và không cho lưu đè", async () => {
  let version = 5.5;
  open("/admin/orgs/?id=o", () => ({ ...ADMIN.orgs, orgs: ADMIN.orgs.orgs.map((o) => ({ ...o, version })) }));
  fireEvent.click(await screen.findByRole("checkbox", { name: /Tải ảnh lên/ }));
  version = 6;
  again();
  await screen.findByText(/Vừa có người khác sửa đơn vị này/);
  expect((screen.getByRole("checkbox", { name: /Tải ảnh lên/ }) as HTMLInputElement).checked).toBe(false);
  expect((button("Xem lại và lưu") as HTMLButtonElement).disabled).toBe(true);
});

test("số từ dữ liệu giả lập luôn có nhãn cạnh số; chưa đo thì là gạch, không phải 0", async () => {
  open("/admin/jobs/", () => ({ ...ADMIN.jobs, p50_s: null, p95_s: null }));
  const card = async (name: string) => (await screen.findByRole("heading", { name })).closest("section")!.textContent;
  expect(await card("Tổng số job")).toMatch(/4Giả lập/);
  expect(await card("Job lỗi")).toMatch(/2Giả lập/);
  expect(await card("Thời gian một job")).toMatch(/^Thời gian một job—chưa có job/);
  expect(document.querySelectorAll("table [data-slot=origin]").length).toBe(1);
  cleanup();
  open("/admin/users/");
  await screen.findByText("4 tài khoản");
  expect(document.querySelectorAll("table [data-slot=origin]").length).toBe(4);
  cleanup();
  open("/");
  await waitFor(() => expect(screen.getAllByText("Giả lập").length).toBe(3));          // job, tài khoản, đơn vị
});

test("kết quả ROP phân biệt bằng hình: tròn là nhãn, vuông là dự đoán; đặc, rỗng, viền đứt", () => {
  const look = (of: "label" | "prediction", value: boolean | null) => { const { container, unmount } = render(<RopShape of={of} value={value} />); const c = container.innerHTML; unmount(); return c; };
  for (const v of [true, false, null]) { expect(look("label", v)).toMatch(/<circle/); expect(look("prediction", v)).toMatch(/<rect/); }
  expect([true, false, null].map((v) => look("prediction", v).match(/class="(mark[^"]*)"/)![1])).toEqual(["mark machine", "mark machine clear", "mark machine unknown"]);
  expect([true, false, null].map((v) => look("label", v).match(/class="(mark[^"]*)"/)![1])).toEqual(["mark", "mark clear", "mark unknown"]);          // màu nói ai đưa ra, hình nói có hay không
});

test("job: bộ lọc đi vào địa chỉ gọi API", async () => {
  open("/admin/jobs/");
  await screen.findByRole("option", { name: "p" });
  fireEvent.change(screen.getByRole("combobox", { name: "Đơn vị" }), { target: { value: "p" } });
  fireEvent.click(button("7 ngày"));
  fireEvent.click(button("Lỗi"));
  await waitFor(() => expect(calls.at(-1)!.path).toBe("/admin/jobs?days=7&org=p&status=failed"));
});

test("đổi quyền: xem trước đúng phần thêm và mất, gửi kèm phiên bản, xong thì theo số mới", async () => {
  let version = 1;
  const now = () => ({ ...ADMIN.users, users: ADMIN.users.users.map((u) => (u.id === "ktv" && version === 2 ? { ...u, perm_version: 2, deny: ["IMAGE_UPLOAD"], grant: ["REPORT_GENERATE"], effective: ["CASE_READ"] } : u)) });
  open("/admin/users/?id=ktv", (c) => (c.method === "PATCH" ? { id: "ktv", perm_version: (version = 2) } : now()));
  const pick = (name: string, value: string) => fireEvent.change(screen.getByRole("combobox", { name: `Cài riêng: ${name}` }), { target: { value } });
  await screen.findByRole("combobox", { name: "Cài riêng: Xem ca" });
  expect(within(screen.getByRole("combobox", { name: "Cài riêng: Xem ca" })).queryByRole("option", { name: "Cấp thêm" })).toBeNull();          // chỉ cấp được quyền trong `grantable`
  expect((button("Xem lại và lưu") as HTMLButtonElement).disabled).toBe(true);
  pick("Tải ảnh lên", "deny");
  pick("Tạo báo cáo", "grant");
  expect(screen.getByText("đơn vị đã tắt tính năng này")).toBeTruthy();
  expect(screen.getByText("Thêm 0 quyền, bớt 1 quyền.")).toBeTruthy();
  expect((button("Khóa tài khoản") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(button("Xem lại và lưu"));
  const box = await dialog();
  expect(box.textContent).toMatch(/Sẽ mất.*Tải ảnh lên/);
  expect(box.textContent).not.toMatch(/Sẽ có thêm/);
  fireEvent.click(within(box).getByRole("button", { name: "Lưu thay đổi" }));
  await screen.findByText("Đã lưu.");
  expect(changes()).toEqual([{ method: "PATCH", path: "/admin/users/ktv", body: { perm_version: 1, roles: ["technician"], grant: ["REPORT_GENERATE"], deny: ["IMAGE_UPLOAD"] } }]);
  await waitFor(() => expect((screen.getByRole("combobox", { name: "Cài riêng: Tải ảnh lên" }) as HTMLSelectElement).value).toBe("deny"));
});

test("đổi quyền: quyền do hệ thống cấp chỉ chặn được; chính mình thì chỉ xem", async () => {
  open("/admin/users/?id=bs");
  const select = await screen.findByRole("combobox", { name: "Cài riêng: Thống kê liên đơn vị" });
  expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Do hệ thống cấp", "Chặn"]);
  cleanup();
  open("/admin/users/?id=u1");
  await screen.findByText(/không đổi được quyền hay trạng thái của chính mình/);
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.queryByRole("button", { name: /Khóa|Lưu|lưu/ })).toBeNull();
  expect(screen.getAllByRole("checkbox").every((c) => c.matches(":disabled"))).toBe(true);
});

test("người khác vừa sửa cùng tài khoản: giữ phần đang sửa, không cho lưu đè", async () => {
  let version = 1;
  open("/admin/users/?id=ktv", (c) => (c.path === "/admin/users" ? { ...ADMIN.users, users: ADMIN.users.users.map((u) => ({ ...u, perm_version: version })) } : undefined));
  fireEvent.click(await screen.findByRole("checkbox", { name: /Bác sĩ/i }));
  version = 2;
  again();
  await screen.findByText(/Vừa có người khác sửa tài khoản này/);
  expect((button("Xem lại và lưu") as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByRole("checkbox", { name: /Bác sĩ/i }) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(button("Bỏ phần đang sửa và xem số mới"));
  expect((screen.getByRole("checkbox", { name: /Bác sĩ/i }) as HTMLInputElement).checked).toBe(false);
});

test("xem trước quyền cùng công thức với API: chặn thắng cấp thêm, đơn vị tắt thì không có", () => {
  const roles = ADMIN.users.roles;
  expect(rightsOf({ roles: ["technician"], grant: ["REPORT_GENERATE"], deny: ["CASE_READ"] }, roles, ["CASE_READ", "IMAGE_UPLOAD", "REPORT_GENERATE"]).sort()).toEqual(["IMAGE_UPLOAD", "REPORT_GENERATE"]);
  expect(rightsOf({ roles: ["technician"], grant: ["CASE_READ"], deny: ["CASE_READ"] }, roles, ["CASE_READ"])).toEqual([]);
  expect(rightsOf({ roles: ["sys_admin"], grant: [], deny: [] }, roles, null)).toEqual(["JOB_ADMIN"]);
});

test("đơn vị: tắt tính năng và khóa đều gửi kèm phiên bản đang thấy", async () => {
  open("/admin/orgs/?id=o", (c) => (c.method === "PATCH" ? { id: "o", users: 4 } : undefined));
  fireEvent.click(await screen.findByRole("checkbox", { name: /Tải ảnh lên/ }));
  fireEvent.click(button("Xem lại và lưu"));
  fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu thay đổi" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  expect(changes()).toEqual([{ method: "PATCH", path: "/admin/orgs/o", body: { version: 5.5, features: ["CASE_READ"] } }]);
  cleanup();
  open("/admin/orgs/?id=o", (c) => (c.method === "PATCH" ? { id: "o", users: 4 } : undefined));
  fireEvent.click(await screen.findByRole("button", { name: "Khóa đơn vị" }));
  fireEvent.click(within(await dialog()).getByRole("button", { name: "Khóa đơn vị" }));
  await waitFor(() => expect(changes()).toEqual([{ method: "PATCH", path: "/admin/orgs/o", body: { version: 5.5, status: "locked" } }]));
});

test("0 lỗi chỉ là ổn khi đã có gì để kiểm", () => {
  expect([alarm(2), alarm(2, false), alarm(0), alarm(0, false)]).toEqual(["alert", "alert", "good", "flow"]);
  expect((["warning", "success", "neutral"] as const).map(verdict)).toEqual(["alert", "good", "flow"]);
});

test("biểu đồ job: mỗi kết quả một màu, chú giải chỉ kể những phần đang có", () => {
  const day = (at: string, n: object) => ({ day: at, succeeded: 0, failed: 0, cancelled: 0, queued: 0, running: 0, ...n });
  const { container } = render(<Daily rows={[day("2026-12-01", { succeeded: 400, failed: 1, cancelled: 2 }), day("2026-12-02", { succeeded: 2, running: 3 })]} />);
  expect([...container.querySelectorAll("svg .bar")].map((b) => b.getAttribute("class"))).toEqual(["bar", "bar off", "bar bad", "bar", "bar open"]);
  expect(container.querySelector("figcaption")!.textContent).toBe("xongđã hủychưa xonglỗi");
  const at = [...container.querySelectorAll("svg .bar")].slice(0, 3).map((b) => [Number(b.getAttribute("y")), Number(b.getAttribute("height"))]);
  for (const [i, [top, tall]] of at.entries()) { expect(tall).toBeGreaterThanOrEqual(2); if (i) expect(top + tall).toBeLessThanOrEqual(at[i - 1][0]); }          // một job lỗi giữa 400 vẫn thấy, và chồng lên chứ không đè
  expect(container.querySelector("svg.plot")!.getAttribute("aria-label")).toMatch(/402 xong, 2 đã hủy, 3 chưa xong, 1 lỗi/);
});

test("hạ tầng: chỉ phần đã trả lời mới xanh lục; hỏng hoặc giả lập thì đỏ, chưa bật hay chưa thử thì vàng", async () => {
  open("/admin/system/");
  const look = (name: string) => screen.getByRole("heading", { name, level: 2 }).closest("section")!.className.match(/tile-\w+/)![0];
  await screen.findByRole("heading", { name: "Redis" });
  expect(["MongoDB", "Redis", "Hàng đợi", "Kho tệp", "Mô hình đang dùng"].map(look)).toEqual(["tile-kelp", "tile-coral", "tile-sand", "tile-sand", "tile-coral"]);
});

test("đo tốc độ: chỉ so trong cùng một câu truy vấn, và cách sai không bao giờ là nhanh nhất", async () => {
  const run = (experiment: string, config: string, median_s: number, wrong: number | null = null) => ({ experiment, config, scale: "1x", median_s, runs: 5, rss_mb: null, wrong });
  open("/admin/data/", (c) => (c.path === "/admin/data" ? { ...(ADMIN_API["/admin/data"] as object), bench: [run("E10", "a:pushdown", 1), run("E10", "a:parquet", 2), run("E10", "b:parquet", 5), run("E10", "b:pushdown", 9), run("E19", "A_khong_pipeline", 1, 11), run("E19", "B_pipeline", 3, 0)] } : undefined));
  await screen.findByText("Các lần đo tốc độ");
  const rows = [...document.querySelectorAll("section[aria-label*='dữ liệu 1x'] li")];
  expect(rows.map((r) => /nhanh nhất/.test(r.textContent!))).toEqual([true, false, true, false, false, false]);
  expect(rows.map((r) => r.querySelector(".grow-x")!.className.match(/bg-\S+/)![0])).toEqual(["bg-chart-1", "bg-input", "bg-chart-1", "bg-input", "bg-warning", "bg-success"]);
});

test("nhật ký: thẻ ghi đúng tổng, và chỉ đổi tên khi số của bộ lọc đã về", async () => {
  let go = () => {};
  open("/admin/audit/", (c) => (c.path.includes("action=") ? new Promise((ok) => { go = () => ok({ ...(ADMIN_API["/admin/audit"] as object), total: 7, filtered: true }); }) : undefined));
  const card = (name: string) => screen.getByRole("heading", { name }).closest("section")!;
  await screen.findByRole("heading", { name: "Việc đã ghi" });
  expect(card("Việc đã ghi").querySelector(".value")!.textContent).toBe("60");
  expect(within(card("Việc đã ghi")).getByText("Giả lập")).toBeTruthy();
  const pick = screen.getByRole("combobox", { name: "Loại việc" }) as HTMLSelectElement;
  fireEvent.change(pick, { target: { value: pick.options[1].value } });
  await waitFor(() => expect(calls.some((c) => c.path.includes("action="))).toBe(true));
  expect(card("Việc đã ghi").querySelector(".value")!.textContent).toBe("60");
  go();
  await screen.findByRole("heading", { name: "Việc khớp bộ lọc" });
  expect(card("Việc khớp bộ lọc").querySelector(".value")!.textContent).toBe("7");
});

test("thẻ số: tài khoản của đơn vị đã khóa không tính là đang dùng; chưa có thông tin đồng bộ thì không ghi 0", async () => {
  const value = (name: string) => screen.getByRole("heading", { name, level: 2 }).closest("section")!.querySelector(".value")!.textContent;
  const o = (ADMIN_API["/admin/orgs"] as { orgs: object[] }).orgs[0];
  open("/admin/orgs/", (c) => (c.path === "/admin/orgs" ? { ...(ADMIN_API["/admin/orgs"] as object), orgs: [{ ...o, id: "a", status: "active", active_users: 3 }, { ...o, id: "b", status: "locked", active_users: 5 }] } : undefined));
  await screen.findByRole("heading", { name: "Đơn vị đã khóa" });
  expect([value("Đơn vị đang mở"), value("Đơn vị đã khóa"), value("Tài khoản đang dùng")]).toEqual(["1", "1", "3"]);
  cleanup();
  open("/admin/data/", (c) => (c.path === "/admin/data" ? { ...(ADMIN_API["/admin/data"] as object), sync: [], version_count: 31 } : undefined));
  await screen.findByRole("heading", { name: "Bảng chờ đồng bộ" });
  expect([value("Bảng chờ đồng bộ"), value("Phiên bản dữ liệu")]).toEqual(["—", "31"]);
});

test("mô hình: không tự kích hoạt mô hình mình tải lên; số giả lập có nhãn", async () => {
  open("/admin/models/", (c) => (c.method === "POST" ? {} : undefined));
  await screen.findByText("Bạn đã tải lên, cần người khác kích hoạt");
  expect(within(screen.getByRole("region", { name: "Các mô hình đã đăng ký" })).getAllByText("Giả lập")).toHaveLength(1);
  expect(within(screen.getByText("Đang dùng", { selector: "h2" }).closest("section")!).getByText("Giả lập")).toBeTruthy();
  expect(screen.getByText("chưa đo")).toBeTruthy();
  fireEvent.click(button("Kích hoạt net 2"));
  fireEvent.click(within(await dialog()).getByRole("button", { name: "Kích hoạt" }));
  await waitFor(() => expect(changes()).toEqual([{ method: "POST", path: "/admin/models/net.y%3A2/activate", body: { registry_version: 3 } }]));
});

test("bảo mật: điều cần sửa đứng đầu, có đường dẫn tới đúng chỗ; mọi điều API kiểm đều có chữ", async () => {
  open("/admin/security/");
  const list = (await screen.findByText("Các điều đã kiểm")).closest("section")!;
  expect(within(list).getAllByRole("heading", { level: 3 })[0].textContent).toBe(CHECKS.unapproved_system_grant.name);
  expect(within(list).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/admin/users/?id=bs", "/admin/users/?id=bs", "/admin/orgs/?id=o"]);
  expect(Object.keys(CHECKS)).toHaveLength(10);
});

test("nhật ký: chỉ nói phần có hiệu lực, lọc thì về trang đầu", async () => {
  open("/admin/audit/");
  await screen.findByText(/bớt CASE_READ/);
  expect(screen.queryByText("Chặn:")).toBeNull();
  expect(screen.getByText("đang dùng → đã khóa")).toBeTruthy();
  fireEvent.click(button("Trang sau"));
  await waitFor(() => expect(calls.at(-1)!.path).toBe("/admin/audit?page=1"));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: " ktv " } });
  fireEvent.click(button("Tìm"));
  await waitFor(() => expect(calls.at(-1)!.path).toBe("/admin/audit?page=0&who=ktv"));
});

test("dữ liệu: cách nhanh hơn mà trả lời sai thì ghi rõ", async () => {
  open("/admin/data/");
  await screen.findByText("Sai 11 con số so với đáp án chuẩn");
  expect(screen.getByText("Đúng hết so với đáp án chuẩn")).toBeTruthy();
});

test("lịch sử pipeline: kết quả theo bước cuối, bước lỗi có lý do, đổi được lần chạy", async () => {
  const pick = async () => (await screen.findByRole("combobox", { name: "Lần chạy đang xem" })) as HTMLSelectElement;
  open("/admin/pipeline/");
  const box = await pick(), steps = () => document.querySelector("section[aria-labelledby=steps]")!;
  expect(steps().textContent).toContain("Xong, ghi nhận 3 trên 11 bước");          // lần thử đầu lỗi, lần sau đạt nên chuỗi vẫn xong
  expect(steps().textContent).toContain("Lỗi Py4JJavaError, chi tiết nằm trong kho phân tích");
  expect(steps().textContent).toContain("Đóng gói và gắn phiên bản lâu nhất: 6,7 phút, bằng 73% thời gian các bước.");
  expect([...steps().querySelectorAll(".grow-x")].map((b) => b.className.match(/stripes|bg-\S+/)![0])).toEqual(["stripes", "bg-chart-1", "bg-success", "bg-chart-1"]);
  expect(document.body.textContent).toContain("2 lần mới nhất trên 60.");
  expect(document.body.textContent).toContain("không có trong 2 lần mới nhất");
  expect(document.body.textContent).toContain("< 0,01");
  fireEvent.change(box, { target: { value: "bdv-1" } });
  await waitFor(() => expect(steps().textContent).toContain("Tự dừng: dữ liệu không đạt điều kiện kiểm tra"));
  expect(steps().querySelector(".bg-success")).toBeNull();
  await clean();
  cleanup();
  open("/admin/pipeline/", () => ({ total: 0, steps: 0, bad: 0, first: null, copied: null, versions: 0, older_versions: 0, runs: [] }));
  await screen.findByText(/Chưa có lịch sử lần chạy nào/);
});

const chain = (...steps: [string, Step["status"], number][]): Run => ({ id: "r", engines: ["local"], started: 0, ended: 0, commits: [], vcpu_hours: 1, versions: [],
  steps: steps.map(([step, status, started]) => ({ step, status, started, attempt: 1, error: null, seconds: 60, table: null, rows: null })) });
const whole = Object.keys(STEPS).map((k, i): [string, Step["status"], number] => [k, "succeeded", i * 70]);

test("lịch sử pipeline: chỉ báo đạt khi mọi bước đều đạt", () => {
  expect(outcome(chain(...whole))).toEqual({ kind: "success", text: "Đạt mọi bước" });
  const skipped = chain(...whole.map(([k, , at]): [string, Step["status"], number] => [k, k === "j6" ? "failed" : "succeeded", at]));          // J6 lỗi, sau đó chạy tiếp từ J7 trên bảng cũ
  expect([outcome(skipped), full(skipped)]).toEqual([{ kind: "warning", text: "Bước Chia tập chưa đạt" }, false]);
  expect(full(chain(...whole, ["j6", "failed", 900], ["j6", "succeeded", 1000]))).toBe(true);
  expect(outcome(chain(["raw_files", "succeeded", 0])).text).toBe("Chỉ ghi nhận bước Ghi danh tệp gốc");
  expect(outcome(chain(["raw_files", "succeeded", 0], ["j1", "succeeded", 70]))).toEqual({ kind: "neutral", text: "Mới ghi nhận tới bước Đồng bộ ảnh từ MongoDB" });
});

test("lịch sử pipeline: chạy tiếp sau một ngày thì khoảng nghỉ được thu ngắn, các bước chạy cùng lúc vẫn đúng chỗ", () => {
  const r = chain(["j6", "failed", 0], ["j6", "succeeded", 86_460], ["j7", "succeeded", 86_530]);
  expect(layout(r)).toEqual({ at: [{ from: 0, pause: null }, { from: 120, pause: 86_400 }, { from: 190, pause: null }], total: 250 });
  expect(took(r)).toBe(180);
  expect(layout(chain(["j3", "succeeded", 0], ["j4", "succeeded", 10])).at.map((x) => x.from)).toEqual([0, 10]);
  expect(runNames([r, { ...r, id: "s" }, chain(["j1", "failed", 0])], () => "8:00")).toEqual(["8:00, mới ghi nhận tới bước Kiểm tra dữ liệu (r)", "8:00, mới ghi nhận tới bước Kiểm tra dữ liệu (s)", "8:00, lỗi ở bước Đồng bộ ảnh từ MongoDB"]);
});

test("lịch sử pipeline: danh sách bước khớp với pipeline thật", () => {
  const source = readFileSync("../spark/pipeline/steps.py", "utf8");
  expect(Object.keys(STEPS)).toEqual([...source.matchAll(/^    "(\w+)": Step\(/gm)].map((m) => m[1]));
  expect(["raw_files", "j1_colab", "j7"].map(codeOf)).toEqual(["", "J1 Colab", "J7"]);
  expect(stepName("constructor")).toBe("constructor");
});

test("người hiện bằng tên, mã tài khoản còn ở nhật ký; hồ sơ không ghi tên thì hiện mã", async () => {
  open("/admin/audit/");
  await screen.findByText(/bớt CASE_READ/);
  const row = document.querySelectorAll("tbody tr");
  expect(row[0].querySelectorAll("td")[1].textContent).toBe("Nguyễn Văn Anu1");
  expect(row[0].textContent).toContain("Bùi Thị Lan, ktv");
  expect(row[1].textContent).toContain("Trần Thị Bình (b) duyệt");
  cleanup();
  open("/admin/models/");
  await waitFor(() => expect(document.body.textContent).toContain("Trần Thị Bình tải lên, b kích hoạt"));
  cleanup();
  open("/admin/security/");
  expect((await screen.findAllByRole("link", { name: "Phạm Quốc Dũng" }))[0].getAttribute("href")).toContain("id=bs");
});

test("job và hộp xác nhận nói rõ là của ai; trang một tài khoản đứng đầu bằng tên", async () => {
  open("/admin/jobs/");
  fireEvent.click(await screen.findByRole("button", { name: /^Hủy job/ }));
  expect((await dialog()).textContent).toContain("Job của Phạm Quốc Dũng (bs)");
  expect([...document.querySelectorAll("tbody")].some((t) => t.textContent!.includes("Phạm Quốc Dũngo"))).toBe(true);          // tên, rồi tới đơn vị "o"
  cleanup();
  open("/admin/users/?id=ktv");
  await screen.findByRole("heading", { level: 1, name: "Tên ktv" });
  fireEvent.click(button("Khóa tài khoản"));
  expect((await dialog()).textContent).toContain("Khóa Tên ktv (ktv)?");
});

test("tài khoản xếp theo bảng chữ cái tiếng Việt", async () => {
  const [one] = ADMIN.users.users;
  open("/admin/users/", (c) => (c.path === "/admin/users" ? { ...ADMIN.users, users: ["Vũ Hà", "Đỗ Long", "Dương Oanh", "Lê Châu"].map((display_name, i) => ({ ...one, id: `n${i}`, display_name })) } : undefined));
  fireEvent.click(await screen.findByRole("button", { name: /^Tài khoản$/ }));
  await waitFor(() => expect([...document.querySelectorAll("tbody a")].map((a) => a.textContent)).toEqual(["Dương Oanh", "Đỗ Long", "Lê Châu", "Vũ Hà"]));
});
