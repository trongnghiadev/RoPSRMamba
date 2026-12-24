export type Label = { rop: boolean | null; max_stage: number | null; aggressive_rop: boolean | null; plus_status: string | null; treated: boolean | null };
export type Visit = {
  case_id: string; case_code: string; device: string | null; exam_date: string; exam_date_simulated: boolean;
  pma_weeks: number | null; pma_simulated: boolean; label: Label;
  prediction: { rop: boolean; images: number; images_rop: number; simulated: boolean } | null;
  images: { image_id: string; eye: string | null; rop_binary: number | null; rop_stage: number | null; pred: string | null; confidence: number | null; low_confidence: boolean | null }[];
};
export type Timeline = {
  patient_known: boolean; ga_weeks: number | null; axis: "pma" | "exam_date" | null; eye_known: boolean; model_version: string | null;
  visits: Visit[]; events: { type: string; case_id: string }[]; warnings: { type: string; from_case_id: string; to_case_id: string; simulated: boolean }[];
};

export const ROWS = ["5", "4", "3", "2", "1", "Có ROP, không rõ giai đoạn", "Không ROP", "Chưa rõ"] as const;

/** API gộp "không ROP" ở ảnh có nhãn với ảnh chưa rõ (thường là mắt đã điều trị) thành `false`; ở đây coi cả lượt là chưa rõ. */
export const partial = (v: Visit) => v.label.rop === false && v.images.some((i) => i.rop_binary === null);

/** Hàng của một lượt khám. `null` là chưa biết, không được vẽ như "không ROP". */
export function rowOf(v: Visit): number {
  const l = v.label;
  if (l.rop === null || partial(v)) return 7;
  if (!l.rop) return 6;
  return l.max_stage && l.max_stage >= 1 ? 5 - l.max_stage : 5;
}

/** Vị trí 0–1 của từng lượt. Trục giả lập thì chỉ giữ thứ tự, đặt cách đều. Lượt trùng mốc được tách ra tối thiểu `gap`. */
export function positions(t: Timeline, gap = 0.035): number[] {
  const n = t.visits.length;
  const even = t.visits.map((_, i) => (n === 1 ? 0.5 : i / (n - 1)));
  if (!t.axis) return even;
  const v = t.visits.map((x) => (t.axis === "pma" ? x.pma_weeks! : Date.parse(x.exam_date) / 864e5));
  const lo = v[0], span = v[n - 1] - lo;
  if (span <= 0 || gap * (n - 1) > 1) return even;
  const out = v.map((x) => (x - lo) / span);
  for (let i = 1; i < n; i++) out[i] = Math.max(out[i], out[i - 1] + gap);
  return out.map((x) => x / Math.max(1, out[n - 1]));
}

export function labelText(v: Visit): string {
  const l = v.label;
  const base = partial(v) ? "Không ROP ở ảnh có nhãn, còn ảnh chưa rõ" : l.rop === null ? "Chưa rõ" : !l.rop ? "Không ROP" : l.max_stage ? `ROP giai đoạn ${l.max_stage}` : "Có ROP, không rõ giai đoạn";
  return [base, l.aggressive_rop && "thể hung hãn", l.plus_status === "plus" && "plus", l.plus_status === "pre-plus" && "pre-plus", l.treated && "đã điều trị"].filter(Boolean).join(", ");
}

export const EVENTS: Record<string, string> = {
  first_rop: "Lần đầu thấy ROP",
  first_treated: "Lần đầu ghi đã điều trị",
  first_no_rop_after_rop: "Không còn thấy ROP",
};


/** `confidence` là điểm của kết quả được chọn, max(p, 1 − p), ngưỡng 0,5. Đổi về điểm có ROP để khớp với trang chi tiết ảnh. */
export const ropScore = (i: { pred: string | null; confidence: number | null }): number | null =>
  i.confidence === null || i.pred === null ? null : i.pred === "rop" ? i.confidence : 1 - i.confidence;
