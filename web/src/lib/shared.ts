import { dec, int, share } from "./format";

export type Cell = Record<string, string | number | boolean> & { hidden: boolean; patients?: number; rop_rate?: number; rate_margin_95?: number };
export type Table = {
  template: string; month: string; epsilon: number; year?: number; orgs_included: string[]; cells: Cell[]; k_min: number; shown_from: number;
  count_margin_95: number; charged: boolean; epsilon_remaining: number;
};
export type Menu = { epsilon_remaining: number; epsilon_budget: number; templates: { id: string; title: string; epsilon: number; needs_year: boolean; note: string | null }[] };

export const DIMS: Record<string, string> = { ga_weeks: "Tuổi thai (tuần)", birth_weight_g: "Cân nặng lúc sinh (g)", device: "Máy chụp", stage: "Giai đoạn nặng nhất", month: "Tháng" };

export const eps = (x: number) => dec(x, 2);
/** Ngân sách còn đủ để hỏi ít nhất một bảng. */
export const enough = (m: Menu) => m.templates.some((t) => t.epsilon <= m.epsilon_remaining + 1e-9);

/** Tách bảng phẳng của API thành hàng × cột, giữ đúng thứ tự API trả. */
export function grid(cells: Cell[], row: string, col: string) {
  const uniq = (k: string) => [...new Set(cells.map((c) => String(c[k])))];
  const rows = uniq(row), cols = uniq(col);
  const at = new Map(cells.map((c) => [`${c[row]}\u0000${c[col]}`, c]));
  return { rows, cols, cell: (r: string, c: string) => at.get(`${r}\u0000${c}`)! };
}

/** Bậc màu 1–6 theo độ lớn; 0 khi ô bị ẩn. */
export function shade(value: number | undefined, max: number): number {
  return value === undefined || max <= 0 ? 0 : Math.max(1, Math.min(6, Math.ceil((value / max) * 6)));
}

export function describe(c: Cell, margin: number): string {
  if (c.hidden) return "Ẩn vì số đã có nhiễu dưới ngưỡng";
  const n = `${int(c.patients!)} ± ${int(margin)} bệnh nhân`;
  return c.rop_rate === undefined ? n : `${share(c.rop_rate)} ± ${int(c.rate_margin_95! * 100)} điểm phần trăm có ROP, trong ${n}`;
}
