import { dec } from "./format";

export type Minute = { minute: number; queued: number; done: number; failed: number; rop: number; low_confidence: number; drift: number };
export type LiveData = {
  minutes: Minute[]; total: Omit<Minute, "minute">; waiting: number;
  latency_s: { p50: number | null; p95: number | null; over_max: number }; drift_now: boolean; drift_watched: boolean; cost_usd_estimate: number;
};

/** API trả cận trên của ô độ trễ, và `null` khi chưa có số hoặc khi vượt ô cuối (600 giây). */
export function delay(s: number | null, over: number): string {
  if (s === null) return over > 0 ? "> 10 phút" : "—";
  return s < 60 ? `≤ ${dec(s)} giây` : `≤ ${dec(s / 60)} phút`;
}
