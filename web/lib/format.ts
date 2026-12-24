const vi = (o: Intl.NumberFormatOptions = {}) => new Intl.NumberFormat("vi-VN", o);

export const int = (n: number) => vi({ maximumFractionDigits: 0 }).format(n);
export const dec = (n: number, digits = 1) => vi({ maximumFractionDigits: digits }).format(n);
export const pct = (x: number) => `${vi({ maximumFractionDigits: 0 }).format(x * 100)}%`;

// API trả giờ UTC không kèm múi giờ; ngày khám chỉ có nghĩa ở mức ngày nên hiển thị đúng ngày đã ghi
export function day(iso: string) {
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

export const clock = (epochS: number) => new Date(epochS * 1000).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });

/** Vạch chia tròn số từ 0 tới ít nhất `max`. */
export function ticks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * p).find((s) => s >= raw)!);
  const out = [0];
  while (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}
