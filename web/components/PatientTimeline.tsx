"use client";
import Link from "next/link";
import { useState } from "react";
import { day, dec, pct } from "@/lib/format";
import { imageLabel } from "@/lib/image";
import { EVENTS, labelText, positions, rowOf, ROWS, type Timeline, type Visit } from "@/lib/timeline";

const W = 860, L = 190, R = 40, T = 44, STEP = 30, PRED = T + ROWS.length * STEP + 22, H = PRED + 64;

const mark = (t: Timeline, v: Visit, i: number) => (t.axis === "pma" ? `${dec(v.pma_weeks!)} tuần` : t.axis === "exam_date" ? day(v.exam_date) : `Lượt ${i + 1}`);
const prediction = (v: Visit) => v.prediction ? `${v.prediction.rop ? "Có ROP" : "Không ROP"} (${v.prediction.images_rop}/${v.prediction.images} ảnh)${v.prediction.simulated ? ", giả lập" : ""}` : "Chưa có dự đoán";

export function PatientTimeline({ t, canOpen = false }: { t: Timeline; canOpen?: boolean }) {
  const [on, setOn] = useState(0);
  const xs = positions(t).map((p) => L + 16 + p * (W - L - R - 16));
  const y = (row: number) => T + (row + 0.5) * STEP;
  const index = (id: string) => t.visits.findIndex((v) => v.case_id === id);
  const v = t.visits[on];
  // nhãn trục: bỏ bớt khi chen nhau, luôn giữ lượt đầu
  const shown: number[] = [];
  xs.forEach((x, i) => { if (!shown.length || x - xs[shown[shown.length - 1]] > 74) shown.push(i); });
  const simulated = t.visits.some((x) => x.prediction?.simulated);
  return (
    <>
      <p className="muted">
        {t.axis === "pma" ? "Trục ngang là tuổi thai hiệu chỉnh (PMA)." : t.axis === "exam_date" ? "Trục ngang là ngày khám." : "Ngày khám của bộ dữ liệu này là giả lập, nên hình chỉ giữ thứ tự các lượt."}
        {" "}{t.model_version ? `Dự đoán của mô hình ${t.model_version}${simulated ? ", là dự đoán giả lập" : ""}.` : "Chưa có mô hình đang dùng."}
        {!t.eye_known && " Bộ dữ liệu không ghi mắt trái hay phải, nên mốc và cảnh báo so cả lượt khám."}
      </p>
      {t.warnings.map((w) => (
        <p key={w.from_case_id} className="status warn"><span aria-hidden="true">⚠</span> Dự đoán chuyển từ có ROP sang không ROP giữa lượt {index(w.from_case_id) + 1} và lượt {index(w.to_case_id) + 1} mà chưa ghi điều trị. Nên xem lại{w.simulated ? " (dự đoán giả lập)" : ""}; ROP nhẹ có thể tự thoái triển.</p>
      ))}
      <figure className="chart wide">
        <div className="scroll"><svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Nhãn và dự đoán của ${t.visits.length} lượt khám`}>
          {ROWS.map((r, i) => <g key={r}><line x1={L} x2={W - R + 16} y1={y(i)} y2={y(i)} className="grid" /><text x={L - 12} y={y(i) + 4} textAnchor="end">{i < 5 ? `Giai đoạn ${r}` : r}</text></g>)}
          <text x={L - 12} y={PRED + 4} textAnchor="end">Mô hình dự đoán</text>
          <line x1={L} x2={W - R + 16} y1={PRED} y2={PRED} className="grid" />
          {t.events.map((e, i) => {
            const x = xs[index(e.case_id)], end = x > W * 0.7;
            return <g key={e.type}><line className="event" x1={x} x2={x} y1={14 + i * 13} y2={PRED - 14} /><text className="ink" x={x + (end ? -5 : 5)} y={12 + i * 13} textAnchor={end ? "end" : "start"}>{EVENTS[e.type] ?? e.type}</text></g>;
          })}
          {t.visits.map((a, i) => {
            const b = t.visits[i + 1], ra = rowOf(a);
            return b && ra !== 7 && rowOf(b) !== 7 ? <line key={i} className="trend" x1={xs[i]} y1={y(ra)} x2={xs[i + 1]} y2={y(rowOf(b))} /> : null;
          })}
          {t.visits.map((a, i) => {
            const p = a.prediction;
            return (
              <g key={a.case_id} role="button" tabIndex={0} aria-pressed={on === i} className={on === i ? "visit on" : "visit"}
                aria-label={`Lượt ${i + 1}, ${mark(t, a, i)}: nhãn ${labelText(a)}; dự đoán ${prediction(a)}`}
                onClick={() => setOn(i)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOn(i); } }}>
                <title>{`Lượt ${i + 1}: ${labelText(a)}`}</title>
                <rect x={xs[i] - 12} y={T} width={24} height={PRED - T + 16} fill="transparent" />
                <circle cx={xs[i]} cy={y(rowOf(a))} r={6} className={rowOf(a) === 7 ? "dot unknown" : a.label.rop ? "dot" : "dot clear"} />
                {p ? <rect x={xs[i] - 6} y={PRED - 6} width={12} height={12} rx={2} className={p.rop ? "pred" : "pred clear"} /> : <text x={xs[i]} y={PRED + 4} textAnchor="middle">–</text>}
              </g>
            );
          })}
          {shown.map((i) => <text key={i} x={xs[i]} y={PRED + 34} textAnchor="middle">{mark(t, t.visits[i], i)}</text>)}
        </svg></div>
        <figcaption className="legend">
          <span><i className="k dot" />Nhãn có ROP</span><span><i className="k dot clear" />Nhãn không ROP</span><span><i className="k dot unknown" />Chưa rõ</span>
          <span><i className="k pred" />Dự đoán có ROP</span><span><i className="k pred clear" />Dự đoán không ROP</span>
        </figcaption>
      </figure>
      {v && (
        <section>
          <h2>Lượt {on + 1}{t.axis ? `, ${mark(t, v, on)}` : ""}</h2>
          <p aria-live="polite">Nhãn: <strong>{labelText(v)}</strong>. Dự đoán: <strong>{prediction(v)}</strong>. Máy chụp: {v.device ?? "không ghi"}.</p>
          <div className="scroll"><table>
            <thead><tr><th>Ảnh</th><th>Mắt</th><th>Nhãn</th><th>Dự đoán</th><th>Điểm mô hình (chưa hiệu chỉnh)</th></tr></thead>
            <tbody>{v.images.map((m) => (
              <tr key={m.image_id}><td className="id">{canOpen ? <Link href={`/image/?id=${m.image_id}`} aria-label={`Mở ảnh ${m.image_id.slice(0, 12)}`}>{m.image_id.slice(0, 12)}</Link> : m.image_id.slice(0, 12)}</td><td>{m.eye === "OD" ? "phải" : m.eye === "OS" ? "trái" : "không ghi"}</td>
                <td>{imageLabel(m)}</td>
                <td>{m.pred === null ? "—" : m.pred === "rop" ? "Có ROP" : "Không ROP"}</td>
                <td>{m.confidence === null ? "—" : `${pct(m.confidence)}${m.low_confidence ? ", ảnh có cờ chất lượng hoặc drift" : ""}`}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
      )}
      <details>
        <summary>Mọi lượt khám dạng bảng</summary>
        <div className="scroll"><table>
          <thead><tr><th>Lượt</th><th>PMA</th><th>Ngày khám</th><th>Nhãn</th><th>Dự đoán</th></tr></thead>
          <tbody>{t.visits.map((x, i) => <tr key={x.case_id}><td>{i + 1}</td><td>{x.pma_weeks === null ? "—" : `${dec(x.pma_weeks)}${x.pma_simulated ? " (giả lập)" : ""}`}</td><td>{day(x.exam_date)}{x.exam_date_simulated ? " (giả lập)" : ""}</td><td>{labelText(x)}</td><td>{prediction(x)}</td></tr>)}</tbody>
        </table></div>
      </details>
    </>
  );
}
