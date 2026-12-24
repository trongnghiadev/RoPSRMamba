"use client";
import { useState } from "react";
import { clock, int, ticks } from "@/lib/format";
import type { Minute } from "@/lib/live";

const W = 760, H = 240, L = 44, R = 8, T = 22, B = 28;

export function MinuteChart({ rows }: { rows: Minute[] }) {
  const [on, setOn] = useState<number | null>(null);
  const scale = ticks(Math.max(...rows.map((r) => r.done)));
  const top = scale[scale.length - 1];
  const band = (W - L - R) / rows.length;
  const bar = Math.min(24, band - 2);
  const y = (v: number) => H - B - (v / top) * (H - T - B);
  const every = Math.ceil(rows.length / 6);
  const drift = rows.some((r) => r.drift > 0);
  const m = on === null ? null : rows[on];
  return (
    <figure className="rounded-lg border bg-card p-4">
      <div className="min-h-6 text-sm" aria-live="off">
        {m ? <><strong>{int(m.done)} ảnh</strong> lúc {clock(m.minute)}, {int(m.rop)} có ROP{m.drift > 0 && `, ${int(m.drift)} bị báo drift`}{m.failed > 0 && `, ${int(m.failed)} lỗi`}</>
          : <span className="text-muted-foreground">Trỏ hoặc chạm vào một cột để xem số của phút đó.{drift && " Dấu ▲ là phút có cảnh báo drift."}</span>}
      </div>
      <div role="region" aria-label="Biểu đồ số ảnh theo phút" tabIndex={0} className="overflow-x-auto"><svg className="plot min-w-[540px]" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Số ảnh có dự đoán trong ${rows.length} phút gần nhất, cao nhất ${Math.max(...rows.map((r) => r.done))} ảnh một phút`} onPointerLeave={(e) => { if (e.pointerType === "mouse") setOn(null); }}>
        {scale.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v ? "grid-line" : "axis-line"} />
            <text x={L - 8} y={y(v) + 4} textAnchor="end">{int(v)}</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const x = L + i * band + (band - bar) / 2, h = H - B - y(r.done), c = Math.min(4, h);
          return (
            <g key={r.minute} onPointerEnter={() => setOn(i)}>
              <rect x={L + i * band} y={0} width={band} height={H - B} fill="transparent" />
              {h > 0 && <path className={on === i ? "bar on" : "bar"} d={`M${x},${H - B}v${-(h - c)}q0,${-c} ${c},${-c}h${bar - 2 * c}q${c},0 ${c},${c}v${h - c}z`} />}
              {r.drift > 0 && <text className="ink" x={x + bar / 2} y={y(r.done) - 6} textAnchor="middle">▲</text>}
              {i % every === 0 && <text x={x + bar / 2} y={H - 8} textAnchor="middle">{clock(r.minute)}</text>}
            </g>
          );
        })}
      </svg></div>
    </figure>
  );
}
