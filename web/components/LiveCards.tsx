"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { animate } from "motion/react";
import * as m from "motion/react-m";
import { cn } from "cn";
import { clock, int, share, ticks } from "@/lib/format";
import type { Minute } from "@/lib/live";

/** Thẻ hiện dần khi mở trang, lệch nhịp theo `turn`, và nổi nhẹ khi trỏ vào. */
export function Card({ turn, className, children }: { turn: number; className?: string; children: React.ReactNode }) {
  return (
    <m.section initial={{ opacity: 0, y: 14, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} whileHover={{ y: -2, transition: { duration: 0.2 } }}
      transition={{ duration: 0.5, delay: 0.25 + turn * 0.07, ease: [0.2, 0.8, 0.2, 1] }} className={cn("lift rounded-xl p-5 xl:p-4", className)}>{children}</m.section>
  );
}

/** Số đổi mượt giữa hai lần đọc API. Chỉ chạy giữa hai số thật, không tự dao động, và lần đầu hiện ngay. */
export function Num({ value, show = int, still = false }: { value: number; show?: (n: number) => string; still?: boolean }) {
  const el = useRef<HTMLSpanElement>(null);
  const last = useRef(value);
  const write = useRef(show);
  useEffect(() => { write.current = show; });
  useLayoutEffect(() => {
    const from = last.current;
    last.current = value;
    const put = (n: number) => { if (el.current) el.current.textContent = write.current(n); };
    if (from === value || still || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return put(value);
    put(from);
    const run = animate(from, value, { duration: 0.6, ease: "easeOut", onUpdate: put, onComplete: () => put(value) });
    return () => run.stop();
  }, [value, still]);
  return <span ref={el} className="num">{show(value)}</span>;
}

/** Nửa vòng tròn từ 0 tới `top`. */
export function Dial({ value, top, label }: { value: number; top: number; label: string }) {
  const arc = "M16 104A88 88 0 0 1 192 104";
  return (
    <svg viewBox="0 0 208 114" role="img" aria-label={label} className="mx-auto block w-full max-w-60">
      <defs><linearGradient id="dial" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stopColor="var(--color-cyan-1)" /><stop offset="1" stopColor="var(--color-cyan-2)" /></linearGradient></defs>
      <path d="M4 104A100 100 0 0 1 204 104" fill="none" stroke="var(--color-input)" strokeWidth="1.5" strokeDasharray="1 7.7" strokeLinecap="round" />
      <path d={arc} fill="none" stroke="var(--color-border)" strokeWidth="10" strokeLinecap="round" />
      {value > 0 && <path d={arc} fill="none" stroke="url(#dial)" strokeWidth="10" strokeLinecap="round" pathLength={1} strokeDasharray={`${Math.min(1, value / top)} 2`} className="transition-[stroke-dasharray] duration-700" />}
    </svg>
  );
}

/** Cột nhỏ theo phút. Cột cuối nhạt hơn vì phút đó đang chạy, chưa đủ số. Chỉ cho thấy dáng; số nằm ở bảng "Theo phút". */
export function Bars({ values }: { values: number[] }) {
  const top = Math.max(1, ...values), w = 100 / values.length;
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true" className="block h-10 w-full">
      {values.map((v, i) => <rect key={i} x={i * w + w * 0.18} width={w * 0.64} y={32 - Math.max(0.8, (v / top) * 31)} height={Math.max(0.8, (v / top) * 31)} fill="currentColor" opacity={i === values.length - 1 ? 0.35 : 0.65} />)}
    </svg>
  );
}

export function Tile({ turn, kind, name, about, chart, children }: { turn: number; kind: string; name: string; about: React.ReactNode; chart?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card turn={turn} className={cn("flex min-h-32 min-w-0 flex-col justify-between gap-2 !p-4", kind)}>
      <h3 className="text-sm leading-snug font-medium">{name}</h3>
      {chart}
      <div><div className="text-[1.75rem] leading-tight font-medium tracking-tight">{children}</div><p className="text-sm leading-snug">{about}</p></div>
    </Card>
  );
}

/** Vị trí của độ trễ trên thang logarit từ 0,5 giây tới 10 phút. API chỉ trả một số cho cả khoảng xem nên không vẽ thành đường theo phút. */
export function DelayScale({ seconds, over }: { seconds: number | null; over: boolean }) {
  const at = seconds === null ? (over ? 1 : null) : Math.min(1, Math.max(0, Math.log(seconds / 0.5) / Math.log(600 / 0.5)));
  return (
    <div aria-hidden="true">
      <div className="relative h-1 rounded-full bg-border">{at !== null && <><div className="part-cyan h-full rounded-full" style={{ width: `${at * 100}%` }} /><i className="absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-card bg-nav" style={{ left: `${at * 100}%` }} /></>}</div>
      <div className="mt-2 flex justify-between text-xs text-muted-foreground"><span>0,5 giây</span><span>10 phút</span></div>
    </div>
  );
}

export type Share = { name: string; part: number; whole: number; fill: string };

export function Shares({ rows, still }: { rows: Share[]; still: boolean }) {
  return (
    <dl className="space-y-3 text-sm">
      {rows.map((r) => {
        const x = r.whole > 0 ? r.part / r.whole : null;
        return (
          <div key={r.name} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1.5">
            <dt>{r.name}</dt>
            <dd className="font-medium">{x === null ? "—" : <Num value={x} show={share} still={still} />}</dd>
            <div aria-hidden="true" className="col-span-2 h-1.5 overflow-hidden rounded-full bg-border"><div className={cn("h-full rounded-full transition-[width] duration-500", r.fill)} style={{ width: `${(x ?? 0) * 100}%` }} /></div>
          </div>
        );
      })}
    </dl>
  );
}

const R = 8, BAND = 50, GAP = 24, TOP = 12, H = TOP + 2 * BAND + GAP + 32;
const LANES = [["Gửi vào", "queued", "text-wave-queued"], ["Có dự đoán", "done", "text-wave-done"]] as const;

/** Hai đường cùng thang đo: ảnh gửi vào và ảnh có dự đoán. Đường dưới tụt lại so với đường trên là hàng đợi đang dài ra. */
export function Wave({ rows }: { rows: Minute[] }) {
  const [picked, setPicked] = useState<number | null>(null);          // giờ của phút đang xem, vì vị trí của nó đổi khi có phút mới hoặc đổi khoảng xem
  const [W, setW] = useState(340);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current || !window.ResizeObserver) return;
    const o = new ResizeObserver(([e]) => { if (e.contentRect.width) setW(Math.round(e.contentRect.width)); });
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  const found = rows.findIndex((row) => row.minute === picked), on = found < 0 ? null : found, last = rows.length - 1;
  const scale = ticks(Math.max(...rows.flatMap((r) => [r.queued, r.done])), 2);
  const top = scale[scale.length - 1];
  const L = 14 + 7 * int(top).length;
  const step = (W - L - R) / Math.max(1, rows.length - 1);
  const x = (i: number) => (rows.length === 1 ? (L + W - R) / 2 : L + i * step);
  const y = (lane: number, v: number) => TOP + lane * (BAND + GAP) + BAND * (1 - v / top);
  const r = on === null ? null : rows[on];
  const drift = rows.some((row) => row.drift > 0);
  const line = (part: Minute[], key: "queued" | "done", lane: number, from: number) => part.map((row, i) => `${i ? "L" : "M"}${x(from + i).toFixed(1)},${y(lane, row[key]).toFixed(1)}`).join("");
  const pick = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width) setPicked(rows[Math.min(last, Math.max(0, Math.round((((e.clientX - box.left) / box.width) * W - L) / step)))].minute);
  };
  return (
    <figure className="relative overflow-hidden rounded-md bg-wave-panel p-2">
        <div aria-hidden="true" className="sweep pointer-events-none absolute inset-y-0 left-0 w-1/4" />
        <div ref={box}><svg viewBox={`0 0 ${W} ${H}`} role="img" className="relative block w-full touch-pan-y" onPointerMove={pick} onPointerDown={pick} onPointerLeave={(e) => { if (e.pointerType === "mouse") setPicked(null); }}
          aria-label={`Ảnh gửi vào và ảnh có dự đoán trong ${rows.length} phút gần nhất, cao nhất ${Math.max(...rows.map((v) => v.done))} ảnh có dự đoán một phút. Số từng phút ở thẻ Theo phút.`}>
          {on !== null && <line x1={x(on)} x2={x(on)} y1={TOP} y2={H - 32} stroke="currentColor" opacity="0.6" />}
          {LANES.map(([name, key, color], lane) => (
            <g key={key} className={color}>
              {[0, top].map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(lane, v)} y2={y(lane, v)} className="text-wave-foreground" stroke="currentColor" opacity="0.18" /><text x={L - 5} y={y(lane, v) + 4} textAnchor="end" fontSize="12" className="text-wave-foreground" fill="currentColor">{int(v)}</text></g>)}
              <path d={line(rows.slice(0, Math.max(1, last)), key, lane, 0)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
              {last > 0 && <path d={line(rows.slice(last - 1), key, lane, last - 1)} fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="3 4" />}
              <circle cx={x(on ?? Math.max(0, last - 1))} cy={y(lane, rows[on ?? Math.max(0, last - 1)][key])} r="3.5" fill="currentColor" />
              <text x={L + 4} y={y(lane, top) + 11} fontSize="12" fill="currentColor">{name}</text>
            </g>
          ))}
          {rows.map((row, i) => row.drift > 0 && <text key={row.minute} x={x(i)} y={H - 17} textAnchor="middle" fontSize="12" fill="currentColor">▲</text>)}
          <text x={L} y={H - 2} fontSize="12" fill="currentColor">{clock(rows[0].minute)}</text>
          {rows.length > 1 && <text x={W - R} y={H - 2} textAnchor="end" fontSize="12" fill="currentColor">{clock(rows[rows.length - 1].minute)}</text>}
        </svg></div>
      <figcaption className="relative mt-1 min-h-10 px-1 text-sm leading-snug">
        {r ? <>{clock(r.minute)}{on === last && " (đang chạy)"}: gửi vào {int(r.queued)}, có dự đoán {int(r.done)}, có ROP {int(r.rop)}{r.drift > 0 && `, bị báo drift ${int(r.drift)}`}{r.failed > 0 && `, lỗi ${int(r.failed)}`}</>
          : <>Trỏ hoặc chạm để xem từng phút. Nét đứt: phút đang chạy.{drift && " ▲: có cảnh báo drift."}</>}
      </figcaption>
    </figure>
  );
}
