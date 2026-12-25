import { Notice, Origin } from "@/components/Common";
import { Card } from "@/components/Card";
import { Table as Grid, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { int, share, ticks } from "@/lib/format";
import { useWidth } from "@/lib/width";
import { type Cell, describe, DIMS, eps, grid, shade, type Table } from "@/lib/shared";

const SHAPE: Record<string, [string, string]> = { rop_rate_by_ga_bw: ["ga_weeks", "birth_weight_g"], stage_by_device: ["device", "stage"] };

export function SharedTable({ table: t, title, note }: { table: Table; title: string; note?: string | null }) {
  const hidden = t.cells.filter((c) => c.hidden).length;
  return (
    <Card className="space-y-4">
      <h2 className="flex flex-wrap items-baseline gap-x-3">{title}{t.year ? `, ${t.year}` : ""} <Origin of="noisy" /></h2>
      {note && <Notice kind="warning">{note}</Notice>}
      <p className="note" aria-live="polite">
        {t.charged ? `Vừa trừ ${eps(t.epsilon)} ε.` : "Bảng này đã hỏi trong tháng, không trừ thêm ε."} Gồm {t.orgs_included.length} đơn vị: {t.orgs_included.join(", ")}.
      </p>
      {hidden === t.cells.length ? <Notice>Mọi ô đều bị ẩn vì số đã có nhiễu dưới ngưỡng.</Notice> : SHAPE[t.template] ? <Heat t={t} /> : <Months t={t} />}
      <p className="note">
        Số bệnh nhân lệch tối đa {int(t.count_margin_95)} so với số thật ở 95% số lần. Ô chỉ hiện khi số đã có nhiễu từ {t.shown_from} trở lên; {hidden} trên {t.cells.length} ô bị ẩn.
        Mỗi bộ dữ liệu chọn ca theo cách riêng nên đây không phải tỉ lệ mắc bệnh.
      </p>
    </Card>
  );
}

function Heat({ t }: { t: Table }) {
  const [row, col] = SHAPE[t.template];
  const g = grid(t.cells, row, col);
  const value = (c: Cell) => (c.hidden ? undefined : c.rop_rate ?? c.patients);
  const max = t.template === "rop_rate_by_ga_bw" ? 1 : Math.max(...t.cells.map((c) => value(c) ?? 0));
  const top = t.template === "rop_rate_by_ga_bw" ? share(1) : `${int(max)} người`;
  return (<>
    <div role="region" aria-label="Bảng nhiệt" tabIndex={0} className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-0.5 text-sm [&_th]:px-3 [&_th]:py-2 [&_th]:text-left [&_th]:font-medium [&_th]:text-muted-foreground [&_thead_tr:last-child_th]:text-right">
        <thead>
          <tr><th rowSpan={2} scope="col">{DIMS[row]}</th><th colSpan={g.cols.length} scope="colgroup">{DIMS[col]}</th></tr>
          <tr>{g.cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
        </thead>
        <tbody>
          {g.rows.map((r) => (
            <tr key={r}><th scope="row">{r}</th>
              {g.cols.map((c) => {
                const x = g.cell(r, c);
                return (
                  <td key={c} className={`num min-w-24 rounded-sm px-3 py-2 text-right heat-${shade(value(x), max)}`} title={describe(x, t.count_margin_95)}>
                    {x.hidden ? "ẩn" : x.rop_rate === undefined ? int(x.patients!) : <><b className="font-semibold">{share(x.rop_rate)}</b><small className="block text-xs whitespace-nowrap">± {int(x.rate_margin_95! * 100)} điểm %, {int(x.patients!)} người</small></>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {max > 0 && <p className="note flex flex-wrap items-center gap-2">Ô càng đậm thì số càng cao: 0<span aria-hidden="true" className="flex gap-0.5">{[1, 2, 3, 4, 5, 6].map((i) => <span key={i} className={`h-3 w-5 rounded-sm border border-input heat-${i}`} />)}</span>{top}</p>}
  </>);
}

const LEAST = 540, H = 260, L = 44, R = 8, T = 16, B = 40;

function Months({ t }: { t: Table }) {
  const e = t.count_margin_95;
  const [box, W] = useWidth(LEAST, LEAST);
  const scale = ticks(Math.max(...t.cells.map((c) => (c.hidden ? 0 : c.patients! + e))));
  const y = (v: number) => H - B - (v / scale[scale.length - 1]) * (H - T - B);
  const band = (W - L - R) / t.cells.length;
  return (
    <figure>
      <div role="region" aria-label="Biểu đồ theo tháng" tabIndex={0} ref={box} className="overflow-x-auto"><svg className="plot min-w-[540px]" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Số bệnh nhân theo tháng, kèm khoảng sai số. Số cụ thể ở bảng bên dưới.">
        {scale.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v ? "grid-line" : "axis-line"} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{int(v)}</text></g>)}
        {t.cells.map((c, i) => {
          const x = L + (i + 0.5) * band;
          return (
            <g key={String(c.month)}>
              <title>{`Tháng ${c.month}: ${describe(c, e)}`}</title>
              <rect x={x - band / 2} y={T} width={band} height={H - T - B} fill="transparent" />
              {c.hidden ? <text x={x} y={H - B - 6} textAnchor="middle">ẩn</text> : <>
                <path className="bar who grow-y" style={{ "--turn": i } as React.CSSProperties} d={`M${x - 12},${H - B}V${y(c.patients!) + 4}q0,-4 4,-4h16q4,0 4,4V${H - B}z`} />
                {["whisker under", "whisker"].map((k) => <path key={k} className={k} d={`M${x},${y(c.patients! + e)}V${y(Math.max(0, c.patients! - e))}m-4,0h8M${x - 4},${y(c.patients! + e)}h8`} />)}
              </>}
              <text x={x} y={H - B + 16} textAnchor="middle">{String(c.month)}</text>
            </g>
          );
        })}
        <text x={L + (W - L - R) / 2} y={H - 4} textAnchor="middle">Tháng</text>
      </svg></div>
      <details className="mt-3"><summary className="link text-sm">Xem dạng bảng</summary>
        <div className="mt-3"><Grid label="Số bệnh nhân theo tháng"><TableHeader><tr><TableHead>Tháng</TableHead><TableHead num>Bệnh nhân</TableHead></tr></TableHeader>
          <TableBody>{t.cells.map((c) => <TableRow key={String(c.month)}><TableCell className="num">{String(c.month)}</TableCell><TableCell num>{c.hidden ? "ẩn" : `${int(c.patients!)} ± ${int(e)}`}</TableCell></TableRow>)}</TableBody></Grid></div>
      </details>
    </figure>
  );
}
