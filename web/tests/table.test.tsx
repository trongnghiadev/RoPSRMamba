import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { type Column, DataTable } from "@/components/DataTable";

type Row = { id: string; n: number | null };
const columns: Column<Row>[] = [
  { id: "turn", header: "Lượt", accessorFn: (_, i) => i + 1 },
  { id: "n", header: "Số", accessorFn: (r) => r.n ?? undefined },
  { id: "id", header: "Mã", cell: ({ row }) => row.original.id },
];
const rows = (n: number): Row[] => Array.from({ length: n }, (_, i) => ({ id: `m${i}`, n: i === 1 ? null : (i * 7) % 100 }));
const table = (data: Row[]) => <DataTable label="Bảng" columns={columns} data={data} rowId={(r) => r.id} />;
const cells = () => [...document.querySelectorAll("tbody tr")].map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent));
const next = () => screen.getByRole("button", { name: "Trang sau" }), back = () => screen.getByRole("button", { name: "Trang trước" });

afterEach(cleanup);

test("bảng: sắp xếp hai chiều, giá trị thiếu luôn cuối, số lượt đi theo dòng", () => {
  render(table(rows(4)));          // 0, thiếu, 14, 21
  expect(cells().map((c) => c[1])).toEqual(["0", "—", "14", "21"]);
  const sort = screen.getByRole("button", { name: "Số" }), head = sort.closest("th")!;
  expect(head.getAttribute("aria-sort")).toBe("none");
  const seen = [0, 1].map(() => { fireEvent.click(sort); return [head.getAttribute("aria-sort"), cells().map((c) => c.slice(0, 2).join(":"))]; });
  expect(seen).toContainEqual(["ascending", ["1:0", "3:14", "4:21", "2:—"]]);
  expect(seen).toContainEqual(["descending", ["4:21", "3:14", "1:0", "2:—"]]);
  expect(screen.getByText("Mã").closest("th")!.hasAttribute("aria-sort")).toBe(false);
});

test("bảng: đọc lại thì giữ trang, sắp xếp thì về trang đầu, ít dòng đi thì nút lùi vẫn chạy", () => {
  const { rerender } = render(table(rows(95)));
  for (let i = 0; i < 6; i++) fireEvent.click(next());
  expect(screen.getByText("Dòng 81 đến 95 trên 95")).toBeTruthy();
  expect([next().getAttribute("aria-disabled"), (next() as HTMLButtonElement).disabled]).toEqual(["true", false]);
  rerender(table(rows(95)));
  expect(screen.getByText("Dòng 81 đến 95 trên 95")).toBeTruthy();
  rerender(table(rows(45)));
  expect(screen.getByText("Dòng 41 đến 45 trên 45")).toBeTruthy();
  fireEvent.click(back());
  expect(screen.getByText("Dòng 21 đến 40 trên 45")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Số" }));
  expect(screen.getByText("Dòng 1 đến 20 trên 45")).toBeTruthy();
  rerender(table(rows(20)));
  expect(screen.queryByRole("button", { name: "Trang sau" })).toBeNull();
});
