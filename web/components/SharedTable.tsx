import { int, pct, ticks } from "@/lib/format";
import { type Cell, describe, DIMS, eps, grid, shade, type Table } from "@/lib/shared";

const SHAPE: Record<string, [string, string]> = { rop_rate_by_ga_bw: ["ga_weeks", "birth_weight_g"], stage_by_device: ["device", "stage"] };

export function SharedTable({ table: t, title, note }: { table: Table; title: string; note?: string | null }) {
  const hidden = t.cells.filter((c) => c.hidden).length;
  return (
    <section className="result">
      <h2>{title}{t.year ? `, ${t.year}` : ""}</h2>
      {note && <p className="status warn"><span aria-hidden="true">⚠</span> {note}</p>}
      <p className="muted" aria-live="polite">
        {t.charged ? `Vừa trừ ${eps(t.epsilon)} ε.` : "Bảng này đã hỏi trong tháng, không trừ thêm ε."} Gồm {t.orgs_included.length} đơn vị: {t.orgs_included.join(", ")}.
      </p>
      {hidden === t.cells.length ? <p>Mọi ô đều bị ẩn vì số bệnh nhân dưới ngưỡng.</p> : SHAPE[t.template] ? <Heat t={t} /> : <Months t={t} />}
      <p className="muted">
        Số bệnh nhân lệch tối đa {int(t.count_margin_95)} so với số thật ở 95% số lần. Ô chỉ hiện khi số đã có nhiễu từ {t.shown_from} trở lên; {hidden} trên {t.cells.length} ô bị ẩn.
        Mỗi bộ dữ liệu chọn ca theo cách riêng nên đây không phải tỉ lệ mắc bệnh.
      </p>
    </section>
  );
}

function Heat({ t }: { t: Table }) {
  const [row, col] = SHAPE[t.template];
  const g = grid(t.cells, row, col);
  const value = (c: Cell) => (c.hidden ? undefined : c.rop_rate ?? c.patients);
  const max = t.template === "rop_rate_by_ga_bw" ? 1 : Math.max(...t.cells.map((c) => value(c) ?? 0));
  return (
    <div className="scroll">
      <table className="heat">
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
                  <td key={c} className={`h${shade(value(x), max)}`} title={describe(x, t.count_margin_95)}>
                    {x.hidden ? "ẩn" : x.rop_rate === undefined ? int(x.patients!) : <><b>{pct(x.rop_rate)}</b><small>± {int(x.rate_margin_95! * 100)} điểm %, {int(x.patients!)} người</small></>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const W = 760, H = 260, L = 44, R = 8, T = 16, B = 40;

function Months({ t }: { t: Table }) {
  const e = t.count_margin_95;
  const scale = ticks(Math.max(...t.cells.map((c) => (c.hidden ? 0 : c.patients! + e))));
  const y = (v: number) => H - B - (v / scale[scale.length - 1]) * (H - T - B);
  const band = (W - L - R) / t.cells.length;
  return (
    <figure className="chart">
      <div className="scroll"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Số bệnh nhân theo tháng, kèm khoảng sai số. Số cụ thể ở bảng bên dưới.">
        {scale.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v ? "grid" : "axis"} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{int(v)}</text></g>)}
        {t.cells.map((c, i) => {
          const x = L + (i + 0.5) * band;
          return (
            <g key={String(c.month)}>
              <title>{`Tháng ${c.month}: ${describe(c, e)}`}</title>
              <rect x={x - band / 2} y={T} width={band} height={H - T - B} fill="transparent" />
              {c.hidden ? <text x={x} y={H - B - 6} textAnchor="middle">ẩn</text> : <>
                <path className="bar" d={`M${x - 12},${H - B}V${y(c.patients!) + 4}q0,-4 4,-4h16q4,0 4,4V${H - B}z`} />
                <path className="whisker" d={`M${x},${y(c.patients! + e)}V${y(Math.max(0, c.patients! - e))}m-4,0h8M${x - 4},${y(c.patients! + e)}h8`} />
              </>}
              <text x={x} y={H - B + 16} textAnchor="middle">{String(c.month)}</text>
            </g>
          );
        })}
        <text x={L + (W - L - R) / 2} y={H - 4} textAnchor="middle">Tháng</text>
      </svg></div>
      <details><summary>Xem dạng bảng</summary>
        <div className="scroll"><table className="num"><thead><tr><th>Tháng</th><th>Bệnh nhân</th></tr></thead>
          <tbody>{t.cells.map((c) => <tr key={String(c.month)}><td>{String(c.month)}</td><td>{c.hidden ? "ẩn" : `${int(c.patients!)} ± ${int(e)}`}</td></tr>)}</tbody></table></div>
      </details>
    </figure>
  );
}
