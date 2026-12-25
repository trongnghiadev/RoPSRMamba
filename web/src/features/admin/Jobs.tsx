import { useState } from "react";
import { cn } from "cn";
import { CircleX, Hourglass, ListChecks, Timer } from "lucide-react";
import { Confirm } from "@/components/Confirm";
import { Notice, Origin, Status, Segments } from "@/components/Common";
import { byName, type Column, DataTable } from "@/components/DataTable";
import { Card, CardHead, Grid, Rows, Stat, alarm } from "@/components/Card";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { JOB_STATES, type JobRow, type JobsData, type JobStatus, modelParts, nameOf, type Names, reason, withId } from "@/lib/admin";
import { send } from "@/lib/api";
import { day, int, moment, seconds, share, ticks } from "@/lib/format";
import { useWidth } from "@/lib/width";
import { Board } from "./Board";

const SPANS = [7, 30, 90];
const SHOW: [JobStatus | "", string][] = [["", "Tất cả"], ["failed", "Lỗi"], ["queued", "Đang chờ"], ["running", "Đang chạy"], ["cancelled", "Đã hủy"]];

export default function Jobs() {
  const [days, setDays] = useState(30);
  const [org, setOrg] = useState("");
  const [status, setStatus] = useState<JobStatus | "">("");
  const path = `/admin/jobs?${new URLSearchParams({ days: String(days), ...(org && { org }), ...(status && { status }) })}`;
  return (
    <Board<JobsData> href="/admin/jobs/" path={path} every={30} side={(d) => (
      <div className="flex flex-wrap items-center gap-3">
        <NativeSelect aria-label="Đơn vị" value={org} onChange={(e) => setOrg(e.target.value)}><option value="">Mọi đơn vị</option>{d?.places.map((o) => <option key={o}>{o}</option>)}</NativeSelect>
        <Segments aria-label="Khoảng thời gian">{SPANS.map((n) => <Button key={n} variant="segment" size="segment" aria-pressed={days === n} onClick={() => setDays(n)}>{n} ngày</Button>)}</Segments>
      </div>
    )}>{(d, reload) => {
      const failed = d.by_status.failed ?? 0, open = (d.by_status.queued ?? 0) + (d.by_status.running ?? 0), ended = failed + (d.by_status.succeeded ?? 0);
      const fake = d.simulated > 0 && <Origin of="simulated" />;
      return (
        <>
          {d.simulated > 0 && <Notice>{d.simulated === d.total ? "Mọi job" : `${int(d.simulated)} trên ${int(d.total)} job`} trong khoảng này là giả lập, nên thời gian và tỉ lệ lỗi không nói về hệ thống thật.</Notice>}
          <Grid>
            <Stat tone="model" name="Tổng số job" icon={ListChecks} mark={fake} value={int(d.total)} unit={`trong ${d.days} ngày, gồm ${int(d.images)} lượt ảnh`} />
            <Stat tone={alarm(failed, ended > 0)} name="Job lỗi" icon={CircleX} mark={fake} value={int(failed)} unit={ended ? `${share(failed / ended)} số job đã chạy xong` : "chưa job nào chạy xong"} />
            <Stat tone="flow" name="Đang chờ hoặc chạy" icon={Hourglass} mark={open > 0 && fake} value={int(open)} unit={open ? "job chưa xong" : "không job nào đang chờ"} />
            <Stat tone="model" name="Thời gian một job" icon={Timer} mark={d.p50_s !== null && fake} value={d.p50_s === null ? "—" : seconds(d.p50_s)} unit={d.p95_s === null ? "chưa có job chạy xong" : `là mức giữa, tính từ lúc gửi. 95% job chạy xong trong ${seconds(d.p95_s)}, kể cả job lỗi.`} />
          </Grid>
          {d.total > 0 && <Daily rows={d.per_day} />}
          {d.total > 0 && (
            <div className="grid items-start gap-4 *:min-w-0 @min-[54rem]/content:grid-cols-[3fr_2fr]">
              <Card>
                <CardHead title="Theo đơn vị" />
                <Table label="Job theo đơn vị">
                  <TableHeader><tr><TableHead>Đơn vị</TableHead><TableHead num>Job</TableHead><TableHead num>Lỗi</TableHead><TableHead num>Mức giữa</TableHead><TableHead num>95% xong trong</TableHead></tr></TableHeader>
                  <TableBody>{d.orgs.map((o) => <TableRow key={o.org}><TableCell className="font-medium">{o.org ?? "Không thuộc đơn vị"}</TableCell><TableCell num>{int(o.jobs)}</TableCell><TableCell num>{int(o.failed)}</TableCell><TableCell num className="whitespace-nowrap">{o.p50_s === null ? "—" : seconds(o.p50_s)}</TableCell><TableCell num className="whitespace-nowrap">{o.p95_s === null ? "—" : seconds(o.p95_s)}</TableCell></TableRow>)}</TableBody>
                </Table>
              </Card>
              <Card>
                <CardHead title="Lỗi hay gặp" />
                {d.errors.length === 0 ? <p>Không có job lỗi trong khoảng này.</p>
                  : <Rows>{d.errors.map((e) => <li key={e.error}><b className="num">{int(e.jobs)} job</b><span className="note block [overflow-wrap:anywhere]">{reason(e.error) || "không ghi lý do"}</span></li>)}</Rows>}
              </Card>
            </div>
          )}
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2>Job gần đây</h2>
              <Segments aria-label="Lọc job theo trạng thái">{SHOW.map(([k, name]) => <Button key={k} variant="segment" size="segment" aria-pressed={status === k} onClick={() => setStatus(k)}>{name}</Button>)}</Segments>
            </div>
            {d.recent.length ? <DataTable label="Job gần đây" data={d.recent} rowId={(j) => j.id} columns={columns(reload, d.names)} page={10} /> : <Notice>Không có job nào khớp với bộ lọc.</Notice>}
            <p className="note">Tối đa 100 job mới nhất. Job tự xóa sau 90 ngày. Bảng không hiện mã ca hay mã ảnh.</p>
          </div>
        </>
      );
    }}</Board>
  );
}

const columns = (reload: () => void, names: Names): Column<JobRow>[] => [
  { id: "created", header: "Gửi lúc", accessorFn: (j) => j.created, cell: ({ getValue }) => moment(getValue()), meta: { className: "num min-w-28" } },
  { id: "status", header: "Trạng thái", accessorFn: (j) => JOB_STATES[j.status].text, meta: { className: "min-w-36" }, cell: ({ row: { original: j } }) => {
    const s = JOB_STATES[j.status], why = j.status === "failed" ? reason(j.error, j.reasons) : "";
    return <><span className="whitespace-nowrap"><Status kind={s.kind} busy={s.busy}>{s.text}</Status></span>{why && <span className="note mt-1.5 block [overflow-wrap:anywhere]">{why}</span>}</>;
  } },
  { id: "task", header: "Việc", accessorFn: (j) => (j.task === "gradcam" ? "Grad-CAM" : "Dự đoán"), meta: { className: "whitespace-nowrap" }, cell: ({ getValue, row }) => <>{getValue()}<span className="note block">{int(row.original.images)} ảnh{row.original.simulated && <>, <Origin of="simulated" /></>}</span></> },
  { id: "took", header: "Mất", accessorFn: (j) => j.took_s ?? undefined, cell: ({ getValue }) => (getValue() === undefined ? "—" : seconds(getValue())), meta: { num: true, className: "whitespace-nowrap" } },
  { id: "who", header: "Người gửi", accessorFn: (j) => nameOf(names, j.user), sortingFn: byName, cell: ({ getValue, row: { original: j } }) => <>{getValue()}<span className="note block">{j.org}</span></> },
  { id: "model", header: "Mô hình", accessorFn: (j) => j.model_version, cell: ({ getValue }) => { const m = modelParts(getValue()); return <><span className="whitespace-nowrap">{m.name}</span><span className="note block">{m.version}</span></>; } },
  { id: "do", header: "Thao tác", meta: { hideName: true, className: "text-right whitespace-nowrap" }, cell: ({ row: { original: j } }) => j.can === "cancel"
    ? <Confirm size="sm" title="Hủy job này?" yes="Hủy job" run={() => send("POST", `/admin/jobs/${encodeURIComponent(j.id)}/cancel`)} done={reload} aria-label={`Hủy job gửi lúc ${moment(j.created)}`}
        about={<><p>Job của {withId(names, j.user)}, {int(j.images)} ảnh, gửi lúc {moment(j.created)}.</p><p>Ảnh chưa chạy sẽ bị bỏ qua. Ảnh đã có dự đoán vẫn giữ dự đoán đó.</p></>}>Hủy</Confirm>
    : j.can === "retry"
      ? <Confirm size="sm" title="Chạy lại job này?" yes="Chạy lại" run={() => send("POST", `/admin/jobs/${encodeURIComponent(j.id)}/retry`)} done={reload} aria-label={`Chạy lại job gửi lúc ${moment(j.created)}`}
          about={<><p>Job của {withId(names, j.user)}, {int(j.images)} ảnh, gửi lúc {moment(j.created)}.</p><p>Chỉ các ảnh chưa có kết quả được gửi lại, dùng đúng mô hình lúc gửi.</p></>}>Chạy lại</Confirm>
      : null },
];

const H = 230, L = 48, R = 12, T = 14, B = 28;

type Day = JobsData["per_day"][number];
/** Các phần của một cột, từ dưới lên: tên, số job, màu của cột và của chú giải. Phần lỗi nằm trên cùng, kẻ sọc để không chỉ khác màu. */
const PARTS: [string, (d: Day) => number, string, string][] = [
  ["xong", (d) => d.succeeded, "", "bg-chart-1"], ["đã hủy", (d) => d.cancelled, "off", "bg-input"],
  ["chưa xong", (d) => d.queued + d.running, "open", "bg-waiting"], ["lỗi", (d) => d.failed, "bad", "stripes"],
];

/** Số job mỗi ngày, tách theo kết quả. */
export function Daily({ rows, about, side }: { rows: JobsData["per_day"]; about?: string; side?: React.ReactNode }) {
  const [on, setOn] = useState<number | null>(null);
  const [box, W] = useWidth(300, 300);
  const all = rows.map((r) => r.succeeded + r.failed + r.cancelled + r.queued + r.running);
  const scale = ticks(Math.max(1, ...all)), top = scale[scale.length - 1];
  const band = (W - L - R) / rows.length, wide = Math.max(2, Math.min(28, band * 0.7));
  const x = (i: number) => L + (i + 0.5) * band, y = (v: number) => H - B - (v / top) * (H - T - B);
  const every = Math.ceil(rows.length / Math.max(2, Math.floor((W - L - R) / 64)));
  const r = on === null ? null : rows[on], parts = PARTS.filter(([, of]) => rows.some((d) => of(d) > 0));
  return (
    <Card>
      <CardHead className="!mb-4" title="Số job mỗi ngày" about={about} side={side} />
      <figure>
        <figcaption className="flex min-h-6 flex-wrap items-center gap-x-5 gap-y-1 text-sm">
          {r ? <span><strong>{day(r.day)}</strong>: {int(all[on!])} job{parts.map(([name, of]) => of(r) > 0 && `, ${int(of(r))} ${name}`)}</span>
            : parts.map(([name, , , look]) => <span key={name} className="inline-flex items-center gap-2"><span aria-hidden="true" className={cn("h-3 w-5 rounded-sm", look)} />{name}</span>)}
        </figcaption>
        <div ref={box} role="region" aria-label="Biểu đồ số job mỗi ngày" tabIndex={0} className="overflow-x-auto">
          <svg className="plot min-w-[300px]" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Số job mỗi ngày từ ${day(rows[0].day)} đến ${day(rows[rows.length - 1].day)}: nhiều nhất ${int(Math.max(...all))} job một ngày; ${parts.map(([name, of]) => `${int(rows.reduce((n, d) => n + of(d), 0))} ${name}`).join(", ")}. Số từng ngày ở bảng bên dưới.`} onPointerLeave={() => setOn(null)}>
            <defs><pattern id="soc" width="5.5" height="5.5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="1.5" height="5.5" className="fill-card" /></pattern></defs>
            {scale.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v ? "grid-line" : "axis-line"} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{int(v)}</text></g>)}
            {rows.map((d, i) => {
              let base = H - B;
              return (
                <g key={d.day} onPointerEnter={() => setOn(i)} onPointerDown={() => setOn(i)}>
                  <rect x={x(i) - band / 2} y={0} width={band} height={H} className={cn(on === i ? "fill-muted" : "fill-transparent")} />
                  {PARTS.map(([name, of, look]) => {
                    if (!of(d)) return null;
                    const tall = Math.max(3, H - B - y(of(d))), at = { x: x(i) - wide / 2, y: base - tall, width: wide, height: tall - (base < H - B ? 1 : 0), rx: Math.min(2, wide / 2) };
                    base -= tall;
                    return <g key={name} className="grow-y"><rect className={cn("bar", look)} {...at} />{look === "bad" && <rect fill="url(#soc)" {...at} />}</g>;
                  })}
                  {(rows.length - 1 - i) % every === 0 && <text x={Math.min(x(i), W - 20)} y={H - 8} textAnchor="middle">{day(d.day).slice(0, 5)}</text>}
                </g>
              );
            })}
          </svg>
        </div>
      </figure>
      <details className="mt-3">
        <summary className="link text-sm">Xem dạng bảng</summary>
        <div className="mt-3">
          <Table tall label="Số job mỗi ngày">
            <TableHeader><tr><TableHead>Ngày</TableHead><TableHead num>Xong</TableHead><TableHead num>Lỗi</TableHead><TableHead num>Đã hủy</TableHead><TableHead num>Chưa xong</TableHead></tr></TableHeader>
            <TableBody>{rows.map((d) => <TableRow key={d.day}><TableCell className="num">{day(d.day)}</TableCell><TableCell num>{int(d.succeeded)}</TableCell><TableCell num>{int(d.failed)}</TableCell><TableCell num>{int(d.cancelled)}</TableCell><TableCell num>{int(d.queued + d.running)}</TableCell></TableRow>).reverse()}</TableBody>
          </Table>
        </div>
      </details>
    </Card>
  );
}
