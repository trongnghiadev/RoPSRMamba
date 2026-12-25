import axe from "axe-core";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import "@/features/explore";
import { saveSession } from "@/lib/api";
import { choices, FILTERS, readSearch } from "@/lib/explore";
import { renderApp } from "./app";

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const shot = (id: string, o = {}) => ({ image_id: id, source: "s", device: null, eye: null, width: 640, height: 480, split: "train", status: "ingested", exclude_reason: null,
  label: { rop_binary: null, rop_stage: null, aggressive_rop: null, plus_status: null, treated: null }, qc_flags: [], near: 0, exact: 0, thumb: null, ...o });
const list = (o = {}) => ({ summary: { used: 60, excluded: 1, unknown: 2, groups: 0 }, page: 0, page_size: 24, total: 60, rows: [shot("i1")],
  facets: { label: { rop: 30, no_rop: 5, stage_4: 0 }, split: { train: 60 }, flag: { none: 59, la_lam: 1 }, dup: { near: 0, exact: 0 }, device: { none: 60 }, source: { s: 60 }, status: { ingested: 60, excluded: 1 } }, ...o });

function open(search: string, answer: (path: string) => Response | Promise<Response>) {
  history.replaceState(null, "", `/explore/${search}`);
  saveSession({ userId: "u", token: "t" });
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const p = url.replace(/^\/api/, "");
    if (p === "/me") return reply({ id: "u", name: "An", org_id: "o", permissions: ["IMAGE_VIEW", "RESULT_VIEW"] });
    asked.push(p);
    return answer(p);
  }));
  renderApp();
  return asked;
}
async function clean() {
  const r = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(r.violations.map((v) => v.id)).toEqual([]);
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear(); });

test("địa chỉ: bỏ giá trị lạ, giữ số trang hợp lệ", () => {
  expect(readSearch({ label: "rop", split: "zzz", status: "ingested", device: "Máy X", p: "3" })).toEqual({ chosen: { label: "rop", device: "Máy X" }, page: 2, groups: false });
  expect(["0", "-1", "abc", "99999", undefined].map((p) => readSearch({ p }).page)).toEqual([0, 0, 0, 0, 0]);
  expect(readSearch({ label: "constructor", view: "groups" })).toEqual({ chosen: {}, page: 0, groups: true });
});

test("lựa chọn hết ảnh thì ẩn, trừ khi đang chọn; mã lạ vẫn hiện, xếp cuối", () => {
  const [label, , flag] = FILTERS;
  expect(choices(label, { no_rop: 5, rop: 30, stage_4: 0 }).map((c) => c.text)).toEqual(["Có ROP (30)", "Không ROP (5)"]);
  expect(choices(label, { rop: 1, stage_4: 0 }, "stage_4").map((c) => c.value)).toEqual(["rop", "stage_4"]);
  expect(choices(flag, { none: 1 }, "constructor").map((c) => c.text)).toEqual(["Không có lưu ý (1)", "constructor (0)"]);
  expect(choices(label, { rop: 9 }, undefined, true).map((c) => c.text)).toEqual(["Có ROP"]);
  expect(choices(flag, { la_lam: 1, too_dark: 2 }).map((c) => c.text)).toEqual(["Ảnh quá tối (2)", "la_lam (1)"]);
});

test("chọn bộ lọc: đổi địa chỉ, về trang đầu, hỏi API đúng tham số; nút Quay lại trả bộ lọc cũ", async () => {
  const asked = open("?split=train&p=2", () => reply(list({ page: 1 })));
  fireEvent.change(await screen.findByRole("combobox", { name: "Nhãn" }), { target: { value: "rop" } });
  await waitFor(() => expect(asked.at(-1)).toBe("/orgs/o/images?label=rop&split=train&page=0"));
  expect(asked[0]).toBe("/orgs/o/images?split=train&page=1");
  expect(new URLSearchParams(location.search).get("p")).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Nguồn" })).toBeNull();          // chỉ có một nguồn thì không có gì để chọn
  history.back();
  await waitFor(() => expect((screen.getByRole("combobox", { name: "Nhãn" }) as HTMLSelectElement).value).toBe(""));
  expect(location.search).toBe("?split=train&p=2");
  fireEvent.click(await screen.findByRole("button", { name: "Bỏ mọi bộ lọc" }));
  await waitFor(() => expect(location.search).toBe(""));
  expect(document.activeElement?.textContent).toMatch(/ảnh|Đang lọc/);
});

test("ảnh chưa rõ không thành Không ROP; ảnh đã loại nói lý do và không bấm được", async () => {
  open("?status=excluded", () => reply(list({ rows: [shot("x1", { status: "excluded", exclude_reason: "label_conflict_exact_duplicate", split: null, exact: 1 })] })));
  const tile = (await screen.findByText(/Đã loại: có bản sao y hệt mang nhãn khác/)).closest("li")!;
  expect(tile.querySelector('[data-slot="rop"]')!.getAttribute("data-value")).toBe("unknown");
  expect(tile.querySelector("a")).toBeNull();
  expect(tile.textContent).toContain("Có 1 bản sao y hệt".toLowerCase());
});

test("lọc lỗi thì không để danh sách của bộ lọc trước dưới bộ lọc mới", async () => {
  open("", (p) => (p.includes("label=") ? reply({}, 500) : reply(list())));
  fireEvent.change(await screen.findByRole("combobox", { name: "Nhãn" }), { target: { value: "rop" } });
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(document.querySelector('a[href*="id=i1"]')).toBeNull();
  expect((screen.getByRole("combobox", { name: "Nhãn" }) as HTMLSelectElement).value).toBe("rop");          // vẫn chọn lại được
  fireEvent.click(screen.getByRole("button", { name: "Bỏ mọi bộ lọc" }));
  await waitFor(() => expect(document.querySelector('a[href*="id=i1"]')).toBeTruthy());
});

test("trang vượt quá số ảnh thì có đường về trang đầu", async () => {
  open("?p=9", (p) => reply(p.endsWith("page=8") ? list({ page: 8, rows: [] }) : list()));
  fireEvent.click(await screen.findByRole("button", { name: "Về trang đầu" }));
  await waitFor(() => expect(document.querySelector('a[href*="id=i1"]')).toBeTruthy());
});

test("nhóm trùng: điều không khớp thành cảnh báo; chưa so được thì không có số và không phải là ổn", async () => {
  const card = (name: string) => screen.getByRole("heading", { name, level: 2 }).closest("section")!;
  const look = (name: string) => card(name).className.match(/tile-\w+/)![0];
  const none = { label: 0, split: 0, eye: 0, patient: 0 };
  open("?view=groups&p=2", () => reply({ page: 1, page_size: 10, total: 11, differ: { ...none, eye: 1 }, compared: { label: 0, split: 1, eye: 1, patient: 0 },
    groups: [{ differ: ["eye"], unknown: ["label", "patient"], images: [shot("a", { eye: "OD" }), shot("b", { eye: "OS" })] }] }));
  await screen.findByText("Mắt phải");
  expect(["Khác nhãn", "Nằm ở hai tập", "Khác mắt"].map(look)).toEqual(["tile-sand", "tile-kelp", "tile-coral"]);
  expect(card("Khác nhãn").textContent).toContain("—");
  expect(screen.getByText("Thiếu dữ liệu nên chưa so được: nhãn, mã bệnh nhân.")).toBeTruthy();
  expect(screen.getAllByRole("link", { name: /^Mở ảnh/ }).map((a) => a.textContent)).toEqual(["Mở ảnh 1 của nhóm 11", "Mở ảnh 2 của nhóm 11"]);
  await clean();
  cleanup();
  open("?view=groups", () => reply({ page: 0, page_size: 10, total: 0, differ: none, compared: none, groups: [] }));
  await screen.findByText(/Không có nhóm ảnh gần như trùng nào/);
  expect(look("Khác nhãn")).toBe("tile-sand");
});

test("đổi cách xem rồi quay lại thì còn nguyên bộ lọc; bấm cách đang xem thì không đổi gì", async () => {
  const none = { label: 0, split: 0, eye: 0, patient: 0 };
  open("?label=rop&p=2", (p) => reply(p.includes("duplicates") ? { page: 0, page_size: 10, total: 0, differ: none, compared: none, groups: [] } : list({ page: 1 })));
  await screen.findByRole("combobox", { name: "Nhãn" });
  await clean();
  fireEvent.click(screen.getByRole("button", { name: "Mọi ảnh" }));
  expect(location.search).toBe("?label=rop&p=2");
  fireEvent.click(screen.getByRole("button", { name: "Nhóm gần trùng" }));
  await screen.findByText(/Không có nhóm ảnh gần như trùng nào/);
  fireEvent.click(screen.getByRole("button", { name: "Mọi ảnh" }));
  await waitFor(() => expect(location.search).toBe("?label=rop"));
});

test("ô chọn biến mất sau khi bỏ lọc thì tiêu điểm về dòng số ảnh", async () => {
  open("?source=s", () => reply(list()));
  const box = await screen.findByRole("combobox", { name: "Nguồn" });
  box.focus();
  fireEvent.change(box, { target: { value: "" } });
  await waitFor(() => expect(screen.queryByRole("combobox", { name: "Nguồn" })).toBeNull());
  await waitFor(() => expect(document.activeElement?.textContent).toBe("60 ảnh"));
});
