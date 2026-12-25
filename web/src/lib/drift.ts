import { clock, date, dec, int } from "./format";

export type Feature = { counts: number[]; threshold: number; edges?: number[]; names?: string[] };
export type DriftWindow = { from: number; to: number; psi: Record<string, number | null>; alert: string[]; counts: Record<string, number[]> };
export type DriftData = { watched: false } | {
  watched: true; window: number; consecutive: number; images: number; since: number | null; last: number; closed: number;
  alert: string[]; features: Record<string, Feature>; windows: DriftWindow[];
};

export const FEATURES: Record<string, { name: string; about: string }> = {
  brightness: { name: "Độ sáng", about: "Độ sáng trung bình của ảnh, 0 là đen và 255 là trắng." },
  blur_lapvar: { name: "Độ nét", about: "Phương sai Laplace của ảnh, càng thấp thì ảnh thường càng mờ. Cỡ ảnh đổi thì số này cũng đổi." },
  resolution: { name: "Cỡ ảnh", about: "Số điểm ảnh theo chiều ngang và dọc. Đổi máy chụp thường làm cỡ ảnh đổi theo." },
};
export const nameOf = (f: string) => FEATURES[f]?.name ?? f;

const SHOWN = 6;
export type Share = { name: string; now: number; train: number };

/** Tỉ lệ ảnh theo từng khoảng của một cửa sổ và của ảnh huấn luyện. Cỡ ảnh có thể có vài chục loại: giữ những loại lệch nhiều nhất, gộp phần
 *  còn lại; ô cuối của mốc (cỡ hiếm hoặc chưa từng có) luôn được giữ. Cửa sổ không có số đo thì trả danh sách rỗng. */
export function shares(f: Feature, counts: number[]): Share[] {
  const sum = (a: number[]) => a.reduce((s, x) => s + x, 0);
  const n = sum(counts), m = sum(f.counts);
  if (!n || !m) return [];
  const e = f.edges ?? [];
  const label = (i: number) => f.names ? (i === f.names.length - 1 ? "Cỡ hiếm hoặc mới" : f.names[i].replace("x", " × "))
    : i === 0 ? `Dưới ${dec(e[0])}` : i === e.length ? `Từ ${dec(e[i - 1])}` : `${dec(e[i - 1])} – ${dec(e[i])}`;
  const all = f.counts.map((c, i) => ({ name: label(i), now: counts[i] / n, train: c / m }));
  if (!f.names || all.length <= SHOWN + 1) return all;
  const other = all.pop()!;
  const by = all.sort((a, b) => Math.abs(b.now - b.train) - Math.abs(a.now - a.train));
  const rest = by.slice(SHOWN);
  return [...by.slice(0, SHOWN), { name: `${rest.length} cỡ còn lại`, now: sum(rest.map((r) => r.now)), train: sum(rest.map((r) => r.train)) }, other];
}

export type Status = { kind: "warning" | "success" | "neutral"; text: string };

/** PSI và ngưỡng, thêm chữ số khi làm tròn khiến hai số khác nhau trông như bằng nhau. */
export function against(psi: number, threshold: number): [string, string] {
  let n = 2;
  while (n < 6 && psi !== threshold && dec(psi, n) === dec(threshold, n)) n++;
  return [dec(psi, n), dec(threshold, n)];
}

export const moment = (s: number) => `${clock(s)} ${date(s)}`;
/** Câu trạng thái tách thành ý chính và phần giải thích, để ý chính viết to. */
export function headline(text: string): [string, string] {
  const m = /^(.+?)([:.]) (.+)$/s.exec(text);
  return m ? [m[1], m[3][0].toUpperCase() + m[3].slice(1)] : [text.replace(/\.$/, ""), ""];
}

type Watched = Extract<DriftData, { watched: true }>;

/** Đặc trưng đang báo đứng trước, rồi tới đặc trưng vượt ngưỡng ở cửa sổ mới nhất. Còn lại giữ thứ tự cũ, nên khối không nhảy chỗ khi PSI xê dịch. */
export function ranked(d: Watched): string[] {
  const psi = d.windows.at(-1)?.psi ?? {};
  const rank = (f: string) => (d.alert.includes(f) ? 0 : (psi[f] ?? 0) > d.features[f].threshold ? 1 : 2);
  return Object.keys(d.features).sort((a, b) => rank(a) - rank(b));
}

/** Số ngày không có ảnh nào được so, khi đã lâu tới mức số trên trang không còn mới; chưa tới thì là 0. */
export function staleDays(d: Watched, now = Date.now() / 1000): number {
  const days = Math.floor((now - d.last) / 86400);
  return days >= STALE_DAYS ? days : 0;
}

/** PSI gấp mấy lần ngưỡng, bằng lời. */
export function times(psi: number, threshold: number): string {
  if (psi <= threshold) return "không vượt ngưỡng";
  const r = psi / threshold;
  return threshold <= 0 || r < 1.5 ? "vượt ngưỡng" : `gấp ${dec(r, r < 10 ? 1 : 0)} lần ngưỡng`;
}

const STALE_DAYS = 7;

/** Chỉ nói "không có cảnh báo" khi cửa sổ mới nhất đo đủ mọi đặc trưng và ảnh vẫn đang được so. `now`: giây. */
export function status(d: Watched, now = Date.now() / 1000): Status {
  const days = staleDays(d, now);
  const stale = days ? `${int(days)} ngày qua không có ảnh nào được so: đơn vị không gửi ảnh, hoặc việc theo dõi đang tắt.` : "";
  const list = (f: string[]) => f.map((x) => nameOf(x).toLowerCase()).join(", ");
  if (d.alert.length) return { kind: "warning", text: `Đang có cảnh báo drift về ${list(d.alert)}: ảnh mới khác ảnh huấn luyện của đơn vị ở ít nhất ${d.consecutive} cửa sổ liền nhau.${stale && ` ${stale}`}` };
  if (stale) return { kind: "neutral", text: `${stale} Số bên dưới là của lần so trước.` };
  const w = d.windows.at(-1);
  if (!w && d.closed) return { kind: "neutral", text: "Không còn lịch sử các cửa sổ đã xong, nên chưa kết luận được." };
  if (!w) return { kind: "neutral", text: `Chưa đủ ảnh để so: mới có ${d.images} trên ${d.window} ảnh của cửa sổ đầu tiên.` };
  const over = Object.keys(d.features).filter((f) => w.psi[f] !== null && w.psi[f]! > d.features[f].threshold);
  if (over.length) return { kind: "neutral", text: `Cửa sổ mới nhất vượt ngưỡng về ${list(over)}. Hệ thống báo khi vượt ở ${d.consecutive} cửa sổ liền nhau.` };
  const missing = Object.keys(d.features).filter((f) => w.psi[f] === null);
  if (missing.length) return { kind: "neutral", text: `Cửa sổ mới nhất có quá ít số đo về ${list(missing)} nên chưa kết luận được.` };
  return { kind: "success", text: `Không có cảnh báo drift ở cửa sổ mới nhất, xong lúc ${moment(w.to)}.` };
}
