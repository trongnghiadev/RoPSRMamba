import type { State } from "@/lib/admin";

export type Step = { step: string; attempt: number; status: "succeeded" | "failed" | "stopped"; error: string | null; started: number; seconds: number; table: string | null; rows: number | null };
export type Run = { id: string; engines: string[]; started: number; ended: number; commits: string[]; vcpu_hours: number | null; versions: string[]; steps: Step[] };
export type PipelineData = { total: number; steps: number; bad: number; first: number | null; copied: number | null; versions: number; older_versions: number; runs: Run[] };

/** Các bước theo đúng thứ tự chạy, cùng danh sách với `spark/pipeline/steps.py`. */
export const STEPS: Record<string, string> = {
  raw_files: "Ghi danh tệp gốc", j1: "Đồng bộ ảnh từ MongoDB", j1_colab: "Nhận embedding từ Colab", j2: "Chuẩn hóa nhãn", repair: "Sửa bản ghi sai", j3: "Đo chất lượng ảnh",
  j4: "Tìm ảnh trùng", j5: "Tiền xử lý ảnh", j6: "Chia tập", j7: "Kiểm tra dữ liệu", j8: "Đóng gói và gắn phiên bản",
};
export const ENGINES: Record<string, string> = { local: "Máy phát triển", ec2: "EC2", glue: "Glue" };

export const stepName = (s: string) => (Object.hasOwn(STEPS, s) ? STEPS[s] : s);
/** Mã của job trong tài liệu; bước không phải job thì không có. */
export const codeOf = (s: string) => (/^j\d/.test(s) ? s.replace("_", " ").replace(/^j/, "J").replace("colab", "Colab") : "");
/** Thời gian các bước cộng lại, không tính lúc nghỉ: một lần chạy có thể lỗi hôm nay rồi mai mới chạy tiếp. */
export const took = (r: Run) => r.steps.reduce((n, s) => n + s.seconds, 0);

const ALL = Object.keys(STEPS);
/** Lượt chạy cuối của một bước; không có thì chưa chắc là không chạy, vì bước bị ngắt không kịp ghi lại. */
const final = (r: Run, step: string) => r.steps.findLast((s) => s.step === step);
export const unseen = (r: Run) => ALL.filter((k) => !final(r, k));
const done = (r: Run) => ALL.filter((k) => final(r, k)?.status === "succeeded");
export const full = (r: Run) => done(r).length === ALL.length;

/** Kết quả của cả lần chạy. Bước lỗi mà lần thử sau đạt thì không tính là lỗi nữa. */
export function outcome(r: Run): { kind: Exclude<State, "waiting">; text: string } {
  const last = r.steps[r.steps.length - 1], name = stepName(last.step), n = done(r).length;
  if (last.status === "failed") return { kind: "error", text: `Lỗi ở bước ${name}` };
  if (last.status === "stopped") return { kind: "warning", text: `Tự dừng ở bước ${name}` };
  const bad = ALL.find((k) => final(r, k) && final(r, k)!.status !== "succeeded");
  if (bad) return { kind: "warning", text: `Bước ${stepName(bad)} chưa đạt` };
  if (full(r)) return { kind: "success", text: "Đạt mọi bước" };
  if (last.step === "j8") return { kind: "success", text: `Xong, ghi nhận ${n} trên ${ALL.length} bước` };
  return { kind: "neutral", text: n === 1 ? `Chỉ ghi nhận bước ${name}` : `Mới ghi nhận tới bước ${name}` };
}

const LONG = 600, SHORT = 60;
/** Chỗ đặt từng bước trên trục, tính bằng giây. Khoảng nghỉ dài hơn 10 phút thu còn 1 phút để các bước vẫn nhìn được; `pause` là độ dài thật của nó. */
export function layout(r: Run) {
  let cut = 0, end = r.started;
  const at = r.steps.map((s) => {
    const gap = s.started - end, pause = gap > LONG ? gap : null;
    if (pause) cut += pause - SHORT;
    end = Math.max(end, s.started + s.seconds);
    return { from: s.started - r.started - cut, pause };
  });
  return { at, total: end - r.started - cut };
}

/** Tên các lần chạy trong ô chọn; hai lần trông giống nhau thì thêm mã. */
export function runNames(runs: Run[], when: (r: Run) => string) {
  const names = runs.map((r) => { const { text } = outcome(r); return `${when(r)}, ${text[0].toLowerCase()}${text.slice(1)}`; });
  return names.map((n, i) => (names.indexOf(n) === names.lastIndexOf(n) ? n : `${n} (${runs[i].id})`));
}

const STOPS: Record<string, string> = { j7: "Tự dừng: dữ liệu không đạt điều kiện kiểm tra", j8: "Tự dừng: chưa đủ điều kiện để tạo phiên bản" };
export const stepWhy = (s: Step) => (s.status === "stopped" ? (Object.hasOwn(STOPS, s.step) ? STOPS[s.step] : "Tự dừng, lý do nằm trong kho phân tích") : `Lỗi${s.error ? ` ${s.error}` : ""}, chi tiết nằm trong kho phân tích`);
