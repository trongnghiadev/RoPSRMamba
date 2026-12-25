import { Link } from "@/components/Link";
import { useState } from "react";
import { Boxes, CalendarDays, ChevronLeft, ChevronRight, Images } from "lucide-react";
import { Fact, Notice, Origin, Rop, RopShape } from "@/components/Common";
import { type Column, DataTable } from "@/components/DataTable";
import { Card, CardHead, Grid, Stat } from "@/components/Card";
import { Button } from "@/components/ui/button";
import { day, dec, int, share } from "@/lib/format";
import { imageLabel, ropOf } from "@/lib/image";
import { useWidth } from "@/lib/width";
import { EVENTS, labelText, positions, ropScore, rowOf, ROWS, type Timeline, type Visit } from "@/lib/timeline";

const LEAST = 680, L = 190, R = 40, T = 44, STEP = 28, PRED = T + ROWS.length * STEP + 22, H = PRED + 64;

const mark = (t: Timeline, v: Visit, i: number) => (t.axis === "pma" ? `${dec(v.pma_weeks!)} tuần` : t.axis === "exam_date" ? day(v.exam_date) : `Lượt ${i + 1}`);
const score = (i: Visit["images"][number]) => { const p = ropScore(i); return p === null ? "—" : share(p); };
const predicted = (v: Visit) => v.prediction ? `${v.prediction.rop ? "Có ROP" : "Không ROP"} (${v.prediction.images_rop}/${v.prediction.images} ảnh)` : "Chưa có dự đoán";
const prediction = (v: Visit) => `${predicted(v)}${v.prediction?.simulated ? ", giả lập" : ""}`;

type Image = Visit["images"][number];

const imageColumns = (v: Visit, canOpen: boolean): Column<Image>[] => [
  { id: "image", header: "Ảnh", meta: { className: "num" }, cell: ({ row: { original: m } }) => canOpen ? <Link className="link" href={`/image/?id=${m.image_id}`} aria-label={`Mở ảnh ${m.image_id.slice(0, 12)}`}>{m.image_id.slice(0, 12)}</Link> : m.image_id.slice(0, 12) },
  { id: "eye", header: "Mắt", meta: { className: "whitespace-nowrap" }, accessorFn: (m) => m.eye ?? undefined, cell: ({ row: { original: m } }) => m.eye === "OD" ? "phải" : m.eye === "OS" ? "trái" : "không ghi" },
  { id: "label", header: "Nhãn", meta: { className: "whitespace-nowrap" }, cell: ({ row: { original: m } }) => <Rop of="label" value={ropOf(m)}>{imageLabel(m)}</Rop> },
  { id: "pred", header: "Dự đoán", meta: { className: "whitespace-nowrap" }, cell: ({ row: { original: m } }) => m.pred === null ? "Chưa có" : <Rop of="prediction" value={m.pred === "rop"} /> },
  { id: "score", header: `Điểm có ROP (chưa hiệu chỉnh${v.prediction?.simulated ? ", giả lập" : ""})`, meta: { num: true, className: "min-w-44" }, accessorFn: (m) => ropScore(m) ?? undefined, cell: ({ row: { original: m } }) => score(m) },
  { id: "note", header: "Lưu ý", meta: { className: "whitespace-nowrap" }, cell: ({ row: { original: m } }) => m.low_confidence ? "Ảnh có cờ chất lượng hoặc drift" : "" },
];

const visitColumns: Column<Visit>[] = [
  { id: "turn", header: "Lượt", meta: { num: true }, accessorFn: (_, i) => i + 1 },
  { id: "pma", header: "PMA (tuần)", meta: { num: true }, accessorFn: (x) => x.pma_weeks ?? undefined, cell: ({ row: { original: x } }) => x.pma_weeks === null ? "—" : `${dec(x.pma_weeks)}${x.pma_simulated ? " (giả lập)" : ""}` },
  { id: "date", header: "Ngày khám", meta: { className: "num" }, accessorFn: (x) => x.exam_date ?? undefined, cell: ({ row: { original: x } }) => `${day(x.exam_date)}${x.exam_date_simulated ? " (giả lập)" : ""}` },
  { id: "label", header: "Nhãn", cell: ({ row }) => labelText(row.original) },
  { id: "pred", header: "Dự đoán", cell: ({ row }) => prediction(row.original) },
];

export function PatientTimeline({ t, canOpen = false }: { t: Timeline; canOpen?: boolean }) {
  const [on, setOn] = useState(0);
  const [box, W] = useWidth(LEAST, LEAST);
  const xs = positions(t).map((p) => L + 16 + p * (W - L - R - 16));
  const y = (row: number) => T + (row + 0.5) * STEP;
  const index = (id: string) => t.visits.findIndex((v) => v.case_id === id);
  const v = t.visits[on];
  // nhãn trục: bỏ bớt khi chen nhau, luôn giữ lượt đầu
  const shown: number[] = [];
  xs.forEach((x, i) => { if (!shown.length || x - xs[shown[shown.length - 1]] > 74) shown.push(i); });
  const simulated = t.visits.some((x) => x.prediction?.simulated);
  return (
    <div className="space-y-4">
      {t.warnings.map((w) => (
        <Notice key={w.from_case_id} kind="warning">Dự đoán chuyển từ có ROP sang không ROP giữa lượt {index(w.from_case_id) + 1} và lượt {index(w.to_case_id) + 1} mà chưa ghi điều trị. Nên xem lại{w.simulated ? " (dự đoán giả lập)" : ""}; ROP nhẹ có thể tự thoái triển.</Notice>
      ))}
      <Grid>
        <Stat tone="people" name="Lượt khám" icon={CalendarDays} value={int(t.visits.length)} unit={t.patient_known ? "của bệnh nhân này" : "bộ dữ liệu không có mã bệnh nhân nên chỉ hiện lượt này"} />
        <Stat tone={t.visits.some((a) => a.images.length) ? "good" : "flow"} name="Ảnh" icon={Images} value={int(t.visits.reduce((n, a) => n + a.images.length, 0))} unit={`đang dùng được, ở ${t.patient_known ? "mọi lượt khám" : "lượt này"}`} />
        <Stat tone="model" name="Lượt có dự đoán" icon={Boxes} mark={simulated && <Origin of="simulated" />} value={t.model_version ? int(t.visits.filter((a) => a.prediction).length) : "—"} unit={t.model_version ? `trên ${int(t.visits.length)} lượt khám` : "chưa có mô hình đang dùng"} />
      </Grid>
      <Card><CardHead className="!mb-2" title="Nhãn và dự đoán theo lượt khám" about="Bấm một lượt để xem chi tiết bên dưới." /><figure>
          <div role="region" aria-label="Hình nhãn và dự đoán theo lượt khám" tabIndex={0} ref={box} className="overflow-x-auto"><svg className="plot min-w-[680px]" viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Nhãn và dự đoán của ${t.visits.length} lượt khám`}>
            {ROWS.map((r, i) => <g key={r}><line x1={L} x2={W - R + 16} y1={y(i)} y2={y(i)} className="grid-line" /><text x={L - 12} y={y(i) + 4} textAnchor="end">{i < 5 ? `Giai đoạn ${r}` : r}</text></g>)}
            <text x={L - 12} y={PRED + 4} textAnchor="end">Mô hình dự đoán</text>
            <line x1={L} x2={W - R + 16} y1={PRED} y2={PRED} className="grid-line" />
            <rect key={W} className="picked" style={{ transform: `translateX(${xs[on] - 12}px)` }} x={0} y={T} width={24} height={PRED - T + 16} />
            {t.events.map((e, i) => {
              const x = xs[index(e.case_id)], end = x > W * 0.7;
              return <g key={e.type}><line className="event" x1={x} x2={x} y1={14 + i * 13} y2={PRED - 14} /><text className="ink" x={x + (end ? -5 : 5)} y={12 + i * 13} textAnchor={end ? "end" : "start"}>{EVENTS[e.type] ?? e.type}</text></g>;
            })}
            {t.visits.map((a, i) => {
              const b = t.visits[i + 1], ra = rowOf(a);
              return b && ra !== 7 && rowOf(b) !== 7 ? <line key={i} className="trend draw" pathLength={1} style={{ animationDuration: ".35s", animationDelay: `${Math.min(i * 0.12, 0.12 + (i / t.visits.length) * 1.2)}s` }} x1={xs[i]} y1={y(ra)} x2={xs[i + 1]} y2={y(rowOf(b))} /> : null;
            })}
            {t.visits.map((a, i) => {
              const p = a.prediction;
              return (
                <g key={a.case_id} role="button" tabIndex={0} aria-pressed={on === i} className={on === i ? "visit on" : "visit"}
                  aria-label={`Lượt ${i + 1}, ${mark(t, a, i)}: nhãn ${labelText(a)}; dự đoán ${prediction(a)}`}
                  onClick={() => setOn(i)}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOn(i); } }}>
                  <title>{`Lượt ${i + 1}: ${labelText(a)}`}</title>
                  <rect className="hit" x={xs[i] - 12} y={T} width={24} height={PRED - T + 16} fill="transparent" />
                  <circle cx={xs[i]} cy={y(rowOf(a))} r={6} className={rowOf(a) === 7 ? "mark unknown" : a.label.rop ? "mark" : "mark clear"} />
                  {p ? <rect x={xs[i] - 6} y={PRED - 6} width={12} height={12} rx={2} className={p.rop ? "mark machine" : "mark machine clear"} /> : <text x={xs[i]} y={PRED + 4} textAnchor="middle">–</text>}
                </g>
              );
            })}
            {shown.map((i) => <text key={i} x={xs[i]} y={PRED + 34} textAnchor="middle">{mark(t, t.visits[i], i)}</text>)}
          </svg></div>
          <figcaption className="mt-3 space-y-2">
          <div className="note flex flex-wrap gap-x-5 gap-y-1">
            <Key round>Nhãn có ROP</Key><Key round kind="clear">Nhãn không ROP</Key><Key round kind="unknown">Nhãn chưa rõ</Key>
            <Key>Dự đoán có ROP</Key><Key kind="clear">Dự đoán không ROP</Key>
          </div>
          <p className="note">
            {t.axis === "pma" ? "Trục ngang là tuổi thai hiệu chỉnh (PMA)." : t.axis === "exam_date" ? "Trục ngang là ngày khám." : "Ngày khám của bộ dữ liệu này là giả lập, nên hình chỉ giữ thứ tự các lượt."}
            {" "}{t.model_version ? `Dự đoán của mô hình ${t.model_version}${simulated ? ", là dự đoán giả lập" : ""}.` : "Chưa có mô hình đang dùng."}
            {!t.eye_known && " Bộ dữ liệu không ghi mắt trái hay phải, nên mốc và cảnh báo so cả lượt khám."}
          </p>
          </figcaption>
      </figure></Card>
      {v && (
        <div className="grid items-start gap-4 *:min-w-0 @4xl/content:grid-cols-[32fr_68fr]">
          <Card aria-labelledby="visit">
            <div className="flex items-start justify-between gap-3">
              <h2 id="visit" className="!text-xl !leading-tight !font-bold tracking-tight">Lượt {on + 1}{t.axis ? `, ${mark(t, v, on)}` : ""}</h2>
              <div className="flex shrink-0 gap-2">
                <Button variant="outline" size="icon" className="aria-disabled:cursor-default aria-disabled:opacity-60" aria-label="Xem lượt trước" aria-disabled={on === 0} onClick={() => setOn(Math.max(0, on - 1))}><ChevronLeft aria-hidden="true" /></Button>
                <Button variant="outline" size="icon" className="aria-disabled:cursor-default aria-disabled:opacity-60" aria-label="Xem lượt sau" aria-disabled={on === t.visits.length - 1} onClick={() => setOn(Math.min(t.visits.length - 1, on + 1))}><ChevronRight aria-hidden="true" /></Button>
              </div>
            </div>
            <p className="sr-only" aria-live="polite">Đang xem lượt {on + 1}. Nhãn: {labelText(v)}. Dự đoán: {prediction(v)}.</p>
            <dl className="mt-5 grid gap-4 @xl/content:@max-4xl/content:grid-cols-3">
              <Fact name="Nhãn của bộ dữ liệu"><Rop of="label" value={rowOf(v) === 7 ? null : v.label.rop}>{labelText(v)}</Rop></Fact>
              <Fact name="Mô hình dự đoán"><div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">{v.prediction ? <Rop of="prediction" value={v.prediction.rop}>{predicted(v)}</Rop> : predicted(v)}{v.prediction?.simulated && <Origin of="simulated" />}</div></Fact>
              <Fact name="Máy chụp">{v.device ?? "Không ghi"}</Fact>
            </dl>
          </Card>
          <Card><CardHead className="!mb-2" title={`Ảnh của lượt ${on + 1}`} /><DataTable key={v.case_id} label={`Ảnh của lượt ${on + 1}`} data={v.images} rowId={(m) => m.image_id} columns={imageColumns(v, canOpen)} /></Card>
        </div>
      )}
      <details>
        <summary className="link text-sm">Mọi lượt khám dạng bảng</summary>
        <Card className="mt-3"><DataTable label="Mọi lượt khám" data={t.visits} rowId={(x) => x.case_id} columns={visitColumns} /></Card>
      </details>
    </div>
  );
}

function Key({ round = false, kind = "", children }: { round?: boolean; kind?: "" | "clear" | "unknown"; children: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <RopShape of={round ? "label" : "prediction"} value={kind === "unknown" ? null : kind !== "clear"} />
      {children}
    </span>
  );
}
