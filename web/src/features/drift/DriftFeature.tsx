import { useState } from "react";
import { cn } from "cn";
import { Status } from "@/components/Common";
import { Card, CardHead } from "@/components/Card";
import { Link } from "@/components/Link";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { against, type DriftData, type DriftWindow, type Feature, FEATURES, nameOf, shares, times } from "@/lib/drift";
import { dec, moment, share, ticks } from "@/lib/format";
import { useWidth } from "@/lib/width";

const LEAST = 240, H = 220, L = 44, R = 12, T = 22, B = 28;

type Props = { id: string; feature: Feature; windows: DriftWindow[]; first: number; picked: number; onPick: (i: number) => void };

/** PSI của cửa sổ mới nhất, mỗi đặc trưng một thanh. `page`: địa chỉ trang drift, khi thẻ này đứng ở trang khác. Thang là số lần ngưỡng, nên một vạch ngưỡng dùng chung cho mọi thanh. */
export function Ratios({ d, order, newest, page }: { d: Extract<DriftData, { watched: true }>; order: string[]; newest: number; page?: string }) {
  const w = d.windows.at(-1)!;
  const part = (f: string) => { const psi = w.psi[f] ?? 0, limit = d.features[f].threshold; return limit > 0 ? psi / limit : psi > 0 ? 1.25 : 0; };
  const top = Math.max(1.25, ...order.map(part));
  return (
    <Card>
      <CardHead title={`Đặc trưng nào lệch ở cửa sổ ${newest}`} about={page && `Xong lúc ${moment(w.to)}.`} side={page && <Link href={page} className="link text-sm">Xem drift</Link>} />
      <ul className="space-y-5">{order.map((f, i) => {
        const psi = w.psi[f], [value, limit] = psi === null ? [] : against(psi, d.features[f].threshold);
        return (
          <li key={f}>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              {page ? <h3>{nameOf(f)}</h3> : <a className="link inline-flex min-h-6 items-center font-semibold" href={`#dac-trung-${f}`}>{nameOf(f)}</a>}
              {d.alert.includes(f) && <Status kind="warning">Đang báo</Status>}
            </div>
            <p className="mt-1 text-sm">{psi === null ? "không đủ số đo" : <><b className="num">{times(psi, d.features[f].threshold)}</b><span className="text-muted-foreground"> (PSI {value}, ngưỡng {limit})</span></>}</p>
            <div className="relative mt-2 h-2 rounded-full bg-muted" aria-hidden="true">
              <div className={cn("grow-x h-full rounded-full transition-[width] duration-700", part(f) > 1 ? "bg-warning" : "bg-success")} style={{ width: `${(part(f) / top) * 100}%`, "--turn": 2 + i * 2 } as React.CSSProperties} />
              <div className="absolute -inset-y-1 box-content w-0.5 border-x border-card bg-foreground" style={{ left: `${100 / top}%` }} />
            </div>
          </li>
        );
      })}</ul>
      <p className="note mt-5">Vạch đứng là ngưỡng: thanh đỏ đã vượt, thanh xanh lục còn trong ngưỡng. Mỗi đặc trưng có ngưỡng riêng, nên thanh dài gấp đôi vạch nghĩa là PSI gấp đôi ngưỡng.</p>
    </Card>
  );
}

/** Một đặc trưng: PSI qua các cửa sổ và phân bố ở cửa sổ đang chọn. `first`: số thứ tự của cửa sổ đầu danh sách. `wide`: chiếm cả hàng, biểu đồ cạnh bảng. */
export function DriftFeature({ id, feature, windows, first, picked, wide = false, onPick }: Props & { wide?: boolean }) {
  const w = windows[picked], psi = w.psi[id];
  const [value, limit] = psi === null ? [] : against(psi, feature.threshold);
  const rows = shares(feature, w.counts[id]), over = psi !== null && psi > feature.threshold;
  const top = Math.max(0.01, ...rows.flatMap((r) => [r.now, r.train]));
  return (
    <Card className={cn(wide && "@min-[54rem]/content:col-span-2")}>
      <h2 id={`dac-trung-${id}`}>{nameOf(id)}</h2>
      <p className="note mt-1">{FEATURES[id]?.about}</p>
      <p className="mt-2 mb-3">Cửa sổ {first + picked}: {psi === null ? "không đủ số đo để tính PSI."
        : <>PSI <b className="num font-semibold">{value}</b>, {over ? "vượt" : "không vượt"} ngưỡng {limit}{w.alert.includes(id) ? ", đang báo." : "."}</>}</p>
      <div className={cn("grid items-start gap-6 *:min-w-0", wide && "@min-[54rem]/content:grid-cols-2")}>
        <PsiChart {...{ id, feature, windows, first, picked, onPick }} />
        {rows.length > 0 && (
          <Table label={`Phân bố ${nameOf(id).toLowerCase()} ở cửa sổ ${first + picked}`}>
            <TableHeader><tr><TableHead>{feature.names ? "Cỡ ảnh" : "Khoảng"}</TableHead><TableHead><span className="sr-only">Biểu đồ</span></TableHead><TableHead num>Cửa sổ này</TableHead><TableHead num>Huấn luyện</TableHead></tr></TableHeader>
            <TableBody>{rows.map((r, i) => (
              <TableRow key={r.name}>
                <TableCell className="num whitespace-nowrap">{r.name}</TableCell>
                <TableCell className="w-2/5 min-w-24">
                  <div className="relative h-3" aria-hidden="true">
                    <div className="grow-x flex h-full overflow-hidden rounded-r-full bg-chart-1 transition-[width] duration-500" style={{ width: `${(r.now / top) * 100}%`, "--turn": 3 + i } as React.CSSProperties}>
                      {over && r.now > r.train && <div className="ml-auto h-full bg-warning" style={{ width: `${(1 - r.train / r.now) * 100}%` }} />}
                    </div>
                    <div className="absolute -inset-y-1 box-content w-0.5 border-x border-card bg-foreground transition-[left] duration-500" style={{ left: `${(r.train / top) * 100}%` }} />
                  </div>
                </TableCell>
                <TableCell num>{share(r.now)}</TableCell>
                <TableCell num>{share(r.train)}</TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
      </div>
    </Card>
  );
}

function PsiChart({ id, feature, windows, first, picked, onPick }: Props) {
  const [on, setOn] = useState<number | null>(null);
  const [box, W] = useWidth(LEAST, LEAST);
  const at = windows.map((w) => w.psi[id]);
  const scale = ticks(Math.max(feature.threshold, ...at.map((v) => v ?? 0)) * 1.05, 4, 0);
  const band = (W - L - R) / windows.length;
  const x = (i: number) => L + (i + 0.5) * band;
  const y = (v: number) => H - B - (v / scale[scale.length - 1]) * (H - T - B);
  const every = Math.ceil(windows.length / 10);
  const limit = y(feature.threshold), shown = on === null ? null : windows[on];
  const wide = Math.min(30, band * 0.6);
  const alerts = windows.some((w) => w.alert.includes(id));
  return (
    <figure>
      <div className="min-h-6 text-sm">
        {shown ? <><strong>Cửa sổ {first + on!}</strong>, {moment(shown.from)} đến {moment(shown.to)}: {at[on!] === null ? "không đủ số đo" : `PSI ${against(at[on!]!, feature.threshold)[0]}`}{shown.alert.includes(id) && ", đang báo"}</>
          : <span className="text-muted-foreground">PSI theo cửa sổ, đỏ là vượt ngưỡng. Bấm một cửa sổ để xem phân bố.{alerts && " Dấu ▲ là cửa sổ đang báo."}</span>}
      </div>
      <div role="region" aria-label={`Biểu đồ PSI của ${nameOf(id).toLowerCase()}`} tabIndex={0} ref={box} className="overflow-x-auto">
        <svg className="plot min-w-[240px]" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`PSI của ${windows.length} cửa sổ, ngưỡng ${dec(feature.threshold, 2)}: ${at.map((v, i) => `cửa sổ ${first + i} ${v === null ? "thiếu số đo" : `${against(v, feature.threshold)[0]}${v > feature.threshold ? ", vượt ngưỡng" : ""}`}${windows[i].alert.includes(id) ? ", đang báo" : ""}`).join("; ")}`}
          onPointerLeave={(e) => { if (e.pointerType === "mouse") setOn(null); }}>
          <rect key={W} className="picked" style={{ transform: `translateX(${x(picked) - band / 2}px)` }} x={0} y={T} width={band} height={H - T - B} />
          {scale.map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v ? "grid-line" : "axis-line"} />
              <text x={L - 8} y={y(v) + 4} textAnchor="end">{dec(v, 2)}</text>
            </g>
          ))}
          {windows.map((w, i) => (
            <g key={first + i} onPointerEnter={() => setOn(i)} onClick={() => onPick(i)} className="cursor-pointer">
              <rect x={x(i) - band / 2} y={0} width={band} height={H} fill="transparent" />
              {at[i] === null ? <text x={x(i)} y={H - B - 6} textAnchor="middle">–</text> : <rect className={cn("bar grow-y", at[i]! > feature.threshold ? "bad" : "good")} style={{ "--turn": 2 + (i / windows.length) * 10 } as React.CSSProperties} x={x(i) - wide / 2} y={Math.min(y(at[i]!), H - B - 2)} width={wide} height={Math.max(2, H - B - y(at[i]!))} rx={Math.min(4, wide / 2)} />}
              {w.alert.includes(id) && <text className="ink" x={x(i)} y={y(at[i] ?? 0) - 10} textAnchor="middle">▲</text>}
              {(windows.length - 1 - i) % every === 0 && <text x={x(i)} y={H - 8} textAnchor="middle">{first + i}</text>}
            </g>
          ))}
          <line className="event pointer-events-none" x1={L} x2={W - R} y1={limit} y2={limit} />
          <text className="ink halo pointer-events-none" x={L + 4} y={limit - 6}>ngưỡng {dec(feature.threshold, 2)}</text>
        </svg>
      </div>
    </figure>
  );
}
