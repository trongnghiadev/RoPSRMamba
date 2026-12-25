const vi = (o: Intl.NumberFormatOptions = {}) => new Intl.NumberFormat("vi-VN", o);

export const int = (n: number) => vi({ maximumFractionDigits: 0 }).format(n);
export const dec = (n: number, digits = 1) => vi({ maximumFractionDigits: digits }).format(n);
export const pct = (x: number) => `${vi({ maximumFractionDigits: 0 }).format(x * 100)}%`;

/** Tỉ lệ khác 0 không được làm tròn thành 0%, và chưa đủ thì không thành 100%. */
export const share = (x: number) => (x > 0 && x < 0.01 ? "< 1%" : x > 0.99 && x < 1 ? "> 99%" : pct(x));

/** Điểm đứng cạnh ngưỡng: thêm chữ số khi làm tròn khiến hai số khác nhau trông như bằng nhau. */
export function beside(x: number, limit?: number | null) {
  let n = 0;
  while (typeof limit === "number" && n < 4 && x !== limit && dec(x * 100, n) === dec(limit * 100, n)) n++;
  return n ? `${dec(x * 100, n)}%` : share(x);
}

/** Ngưỡng viết đủ chữ số, để không trông nhỏ hơn hay lớn hơn điểm đứng cạnh nó. */
export const bar = (limit: number) => `${dec(limit * 100, 4)}%`;

// API trả giờ UTC không kèm múi giờ; ngày khám chỉ có nghĩa ở mức ngày nên hiển thị đúng ngày đã ghi
export function day(iso: string) {
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

/** Hai chữ đại diện của một tên, hoặc của mã khi không có tên: "Nguyễn Văn An" thành "VA", "usr_qt_ostrava" thành "qo". */
export function initials(name: string) {
  const parts = name.split(/[^\p{L}\d]+/u).filter(Boolean);
  return parts.length > 1 ? parts.slice(-2).map((p) => p[0]).join("") : name.slice(0, 2);
}

export const clock = (epochS: number) => new Date(epochS * 1000).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
export const date = (epochS: number) => new Date(epochS * 1000).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" });

export const moment = (epochS: number) => `${clock(epochS)} ${date(epochS)}`;

export const seconds = (s: number) => (s < 1 ? `${int(s * 1000)} ms` : s < 120 ? `${dec(s)} giây` : `${dec(s / 60)} phút`);

/** Dung lượng theo bội 1024. */
export const size = (b: number) => (b < 1024 ** 2 ? `${dec(b / 1024, 0)} KB` : b < 1024 ** 3 ? `${dec(b / 1024 ** 2)} MB` : `${dec(b / 1024 ** 3)} GB`);

/** Chữ thường không dấu, để gõ "bac si" cũng tìm ra "bác sĩ". */
export const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase();

/** Vạch chia tròn số từ 0 tới ít nhất `max`. `least`: bước nhỏ nhất, 1 cho số đếm. */
export function ticks(max: number, count = 4, least = 1): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(least, [1, 2, 5, 10].map((m) => m * p).find((s) => s >= raw)!);
  const out = [0];
  while (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}
