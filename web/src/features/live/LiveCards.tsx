import { useState } from "react";
import { cn } from "cn";
import { Card, Num } from "@/components/Card";
import { clock, int, share, ticks } from "@/lib/format";
import type { Minute } from "@/lib/live";
import { useWidth } from "@/lib/width";

/** Cột nhỏ theo phút. Cột cuối nhạt hơn vì phút đó đang chạy, chưa đủ số. Chỉ cho thấy dáng; số nằm ở bảng "Theo phút". */
export function Bars({ values }: { values: number[] }) {
  const top = Math.max(1, ...values), w = 100 / values.length;
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true" className="block h-10 w-full">
      {values.map((v, i) => <rect key={i} className="grow-y" style={{ "--turn": i / 4 } as React.CSSProperties} x={i * w + w * 0.18} width={w * 0.64} y={32 - Math.max(0.8, (v / top) * 31)} height={Math.max(0.8, (v / top) * 31)} fill="currentColor" opacity={i === values.length - 1 ? 0.35 : 0.65} />)}
    </svg>
  );
}

export function Tile({ turn, kind, name, about, chart, children }: { turn: number; kind: string; name: string; about: React.ReactNode; chart?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card turn={turn} kind={kind} className="flex min-h-28 flex-col justify-between gap-3 !p-4">
      <div>
        <h3 className="text-sm leading-snug">{name}</h3>
        <div className="value mt-1.5 text-[1.75rem]">{children}</div>
        <p className="mt-1 text-sm leading-snug">{about}</p>
      </div>
      {chart}
    </Card>
  );
}

/** Vị trí của độ trễ trên thang logarit từ 0,5 giây tới 10 phút. API chỉ trả một số cho cả khoảng xem nên không vẽ thành đường theo phút. */
export function DelayScale({ seconds, over }: { seconds: number | null; over: boolean }) {
  const at = seconds === null ? (over ? 1 : null) : Math.min(1, Math.max(0, Math.log(seconds / 0.5) / Math.log(600 / 0.5)));
  return (
    <div aria-hidden="true">
      <div className="relative h-1 rounded-full bg-border">{at !== null && <><div className="h-full rounded-full bg-chart-1" style={{ width: `${at * 100}%` }} /><i className="absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-card bg-foreground" style={{ left: `${at * 100}%` }} /></>}</div>
      <div className="mt-2 flex justify-between text-xs text-muted-foreground"><span>0,5 giây</span><span>10 phút</span></div>
    </div>
  );
}

export type Share = { name: string; part: number; whole: number; fill: string };

export function Shares({ rows, still }: { rows: Share[]; still: boolean }) {
  return (
    <dl className="flex flex-1 flex-col justify-between gap-3 text-sm">
      {rows.map((r) => {
        const x = r.whole > 0 ? r.part / r.whole : null;
        return (
          <div key={r.name} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1.5">
            <dt>{r.name}</dt>
            <dd className="font-bold">{x === null ? "—" : <Num value={x} show={share} still={still} />}</dd>
            <div aria-hidden="true" className="col-span-2 h-1.5 overflow-hidden rounded-full bg-border"><div className={cn("grow-x h-full rounded-full transition-[width] duration-500", r.fill)} style={{ width: `${(x ?? 0) * 100}%` }} /></div>
          </div>
        );
      })}
    </dl>
  );
}

const R = 8, BAND = 78, GAP = 26, TOP = 14, H = TOP + 2 * BAND + GAP + 32;
const LANES = [["Gửi vào", "queued", "text-sand-1"], ["Có dự đoán", "done", "text-ocean-1"]] as const;

/** Hai đường cùng thang đo: ảnh gửi vào và ảnh có dự đoán. Đường dưới tụt lại so với đường trên là hàng đợi đang dài ra. Chữ có viền nền để đọc được khi đường chạy qua. */
export function Wave({ rows }: { rows: Minute[] }) {
  const [picked, setPicked] = useState<number | null>(null);          // giờ của phút đang xem, vì vị trí của nó đổi khi có phút mới hoặc đổi khoảng xem
  const [box, W] = useWidth(340);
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
    <figure className="tile-wave relative overflow-hidden rounded-xl p-4">
        <div aria-hidden="true" className="sweep pointer-events-none absolute inset-y-0 left-0 w-1/4" />
        <div ref={box}><svg viewBox={`0 0 ${W} ${H}`} role="img" className="relative block w-full touch-pan-y" onPointerMove={pick} onPointerDown={pick} onPointerLeave={(e) => { if (e.pointerType === "mouse") setPicked(null); }}
          aria-label={`Ảnh gửi vào và ảnh có dự đoán trong ${rows.length} phút gần nhất, cao nhất ${Math.max(...rows.map((v) => v.done))} ảnh có dự đoán một phút. Số từng phút ở thẻ Theo phút.`}>
          {on !== null && <line x1={x(on)} x2={x(on)} y1={TOP} y2={H - 32} stroke="currentColor" opacity="0.6" />}
          {LANES.map(([name, key, color], lane) => (
            <g key={key} className={color}>
              {[0, top].map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(lane, v)} y2={y(lane, v)} className="text-wave-foreground" stroke="currentColor" opacity="0.18" /><text x={L - 5} y={y(lane, v) + 4} textAnchor="end" fontSize="13" className="text-wave-foreground" fill="currentColor">{int(v)}</text></g>)}
              {last > 1 && <path d={`${line(rows.slice(0, last), key, lane, 0)}V${y(lane, 0)}H${x(0)}Z`} fill="currentColor" opacity="0.16" />}
              <path d={line(rows.slice(0, Math.max(1, last)), key, lane, 0)} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
              {last > 0 && <path d={line(rows.slice(last - 1), key, lane, last - 1)} fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="3 4" />}
              <circle cx={x(on ?? Math.max(0, last - 1))} cy={y(lane, rows[on ?? Math.max(0, last - 1)][key])} r="3.5" fill="currentColor" />
              <text x={L + 4} y={y(lane, top) + 11} fontSize="13" className="text-wave-foreground" fill="currentColor" stroke="var(--color-wave-1)" strokeWidth="3" paintOrder="stroke">{name}</text>
            </g>
          ))}
          {rows.map((row, i) => row.drift > 0 && <text key={row.minute} x={x(i)} y={H - 17} textAnchor="middle" fontSize="13" className="text-coral-1" fill="currentColor">▲</text>)}
          <text x={L} y={H - 2} fontSize="13" fill="currentColor">{clock(rows[0].minute)}</text>
          {rows.length > 1 && <text x={W - R} y={H - 2} textAnchor="end" fontSize="13" fill="currentColor">{clock(rows[rows.length - 1].minute)}</text>}
        </svg></div>
      <figcaption className="relative mt-1 min-h-10 px-1 text-sm leading-snug">
        {r ? <>{clock(r.minute)}{on === last && " (đang chạy)"}: gửi vào {int(r.queued)}, có dự đoán {int(r.done)}, có ROP {int(r.rop)}{r.drift > 0 && `, bị báo drift ${int(r.drift)}`}{r.failed > 0 && `, lỗi ${int(r.failed)}`}</>
          : <>Trỏ hoặc chạm để xem từng phút. Nét đứt: phút đang chạy.{drift && " ▲: có cảnh báo drift."}</>}
      </figcaption>
    </figure>
  );
}
