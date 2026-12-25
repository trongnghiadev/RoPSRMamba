import { useState } from "react";
import { cn } from "cn";
import { CircleX, GitCommitVertical, History, Timer } from "lucide-react";
import { Fact, Notice, Status } from "@/components/Common";
import { type Column, DataTable } from "@/components/DataTable";
import { Card, CardHead, Grid, Stat, alarm } from "@/components/Card";
import { NativeSelect } from "@/components/ui/native-select";
import { date, dec, int, moment, seconds, share, ticks } from "@/lib/format";
import { codeOf, ENGINES, full, layout, outcome, type PipelineData, type Run, runNames, stepName, stepWhy, took, unseen } from "@/lib/pipeline";
import { Board } from "./Board";

export default function Pipeline() {
  const [chosen, setChosen] = useState("");
  return (
    <Board<PipelineData> href="/admin/pipeline/" path="/admin/pipeline">{(d) => {
      if (!d.runs.length) return <Notice>Chưa có lịch sử lần chạy nào. Lịch sử được chép từ kho phân tích sang sau khi pipeline chạy.</Notice>;
      const run = d.runs.find((r) => r.id === chosen) ?? d.runs[0], last = d.runs.find(full), names = runNames(d.runs, (r) => moment(r.started));
      return (
        <>
          <Grid>
            <Stat tone="model" name="Số lần chạy" icon={History} value={int(d.total)} unit={`gồm ${int(d.steps)} lượt chạy bước, từ ${date(d.first!)}`} />
            <Stat tone={alarm(d.bad)} name="Lượt lỗi hoặc tự dừng" icon={CircleX} value={int(d.bad)} unit={`trên ${int(d.steps)} lượt chạy bước đã ghi`} />
            <Stat tone={last ? "model" : "flow"} name="Lần đủ mọi bước gần nhất" icon={Timer} value={last ? seconds(took(last)) : "—"} unit={last ? `các bước cộng lại, bắt đầu lúc ${moment(last.started)}` : d.total > d.runs.length ? `không có trong ${int(d.runs.length)} lần mới nhất` : "chưa lần nào đạt đủ mọi bước"} />
            <Stat tone="people" name="Phiên bản dữ liệu" icon={GitCommitVertical} value={int(d.versions)} unit={d.older_versions ? `${int(d.older_versions)} phiên bản có trước khi bắt đầu ghi lịch sử` : "tính cả những phiên bản đã cũ"} />
          </Grid>
          <Steps key={run.id} run={run} side={d.runs.length > 1 && (
            <NativeSelect aria-label="Lần chạy đang xem" value={run.id} onChange={(e) => setChosen(e.target.value)}>
              {d.runs.map((r, i) => <option key={r.id} value={r.id}>{names[i]}</option>)}
            </NativeSelect>
          )} />
          <div className="space-y-4">
            <h2>Các lần chạy</h2>
            <DataTable label="Các lần chạy pipeline" data={d.runs} rowId={(r) => r.id} columns={COLUMNS} page={10} />
            <p className="note">{d.total > d.runs.length && `${int(d.runs.length)} lần mới nhất trên ${int(d.total)}. `}Thời gian là các bước cộng lại, không tính lúc nghỉ. Bước bị ngắt giữa chừng không kịp ghi lại, nên lần chạy bị ngắt trông giống lần chỉ định chạy một phần. vCPU-giờ là số lõi nhân với thời gian chạy, tức mức cao nhất có thể; chưa quy ra tiền.</p>
          </div>
          <p className="note">Lịch sử được chép từ kho phân tích sang, lần gần nhất có bước mới là {moment(d.copied!)}. Lần đang chạy có thể chưa có ở đây hoặc mới có vài bước đầu.</p>
        </>
      );
    }}</Board>
  );
}

const cores = (h?: number) => (h === undefined ? "—" : h > 0 && h < 0.01 ? "< 0,01" : dec(h, 2));

const COLUMNS: Column<Run>[] = [
  { id: "started", header: "Bắt đầu", accessorFn: (r) => r.started, cell: ({ getValue }) => moment(getValue()), meta: { className: "num min-w-28" } },
  { id: "state", header: "Kết quả", accessorFn: (r) => outcome(r).text, meta: { className: "min-w-44" }, cell: ({ row: { original: r } }) => { const o = outcome(r); return <Status kind={o.kind}>{o.text}</Status>; } },
  { id: "took", header: "Thời gian", accessorFn: took, cell: ({ getValue }) => seconds(getValue()), meta: { num: true, className: "whitespace-nowrap" } },
  { id: "vcpu", header: "vCPU-giờ", accessorFn: (r) => r.vcpu_hours ?? undefined, cell: ({ getValue }) => cores(getValue()), meta: { num: true } },
  { id: "version", header: "Phiên bản tạo ra", accessorFn: (r) => r.versions.join(", "), cell: ({ getValue }) => getValue() || "—", meta: { className: "whitespace-nowrap" } },
  { id: "where", header: "Nơi chạy", accessorFn: (r) => r.engines.map((e) => ENGINES[e] ?? e).join(", "), cell: ({ getValue, row: { original: r } }) => <>{getValue()}<span className="note block"><code className="[overflow-wrap:anywhere]">{r.id}</code></span></>, meta: { className: "min-w-44" } },
];

/** Màu của thanh nói bước đó kết thúc ra sao; bước lỗi còn có sọc để không chỉ khác màu. */
const look = (s: Run["steps"][number]) => (s.status !== "succeeded" ? "stripes" : s.step === "j7" ? "bg-success" : "bg-chart-1");

const pause = (s: number) => (s < 7200 ? seconds(s) : `${dec(s / 3600)} giờ`);

/** Các bước của một lần chạy trên cùng một trục thời gian. */
function Steps({ run, side }: { run: Run; side?: React.ReactNode }) {
  const all = took(run), { at, total } = layout(run), scale = ticks(total / 60, 4, 1), top = scale[scale.length - 1] * 60;
  const slow = run.steps.reduce((a, b) => (b.seconds > a.seconds ? b : a)), none = unseen(run), paused = at.some((x) => x.pause), passed = run.steps.some((s) => s.step === "j7" && s.status === "succeeded"), broken = run.steps.some((s) => s.status !== "succeeded");
  return (
    <Card aria-labelledby="steps">
      <CardHead id="steps" title="Từng bước của lần chạy" side={side} about={run.steps.length > 1 && `${stepName(slow.step)} lâu nhất: ${seconds(slow.seconds)}, bằng ${share(slow.seconds / all)} thời gian các bước.`} />
      <dl className="mb-6 grid grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))] gap-4">
        <Fact name="Kết quả"><Status kind={outcome(run).kind}>{outcome(run).text}</Status></Fact>
        <Fact name="Các bước cộng lại"><span className="num">{seconds(all)}</span></Fact>
        <Fact name="Phiên bản tạo ra">{run.versions.join(", ") || "Không có"}</Fact>
        <Fact name="Mã nguồn">{run.commits.length ? run.commits.map((c) => <code key={c} className="mr-2">{c.slice(0, 7)}</code>) : "không rõ"}</Fact>
      </dl>
      <ol className="space-y-4">
        {run.steps.map((s, i) => (
          <li key={`${s.step}${s.started}`}>
            {at[i].pause && <p className="note mb-3">Nghỉ {pause(at[i].pause!)} rồi mới chạy tiếp</p>}
            <p className="flex max-w-none flex-wrap items-baseline justify-between gap-x-4 text-sm">
              <span><span className="font-medium">{stepName(s.step)}</span>{codeOf(s.step) && <span className="text-muted-foreground"> · {codeOf(s.step)}</span>}{s.attempt > 1 && <span className="text-muted-foreground"> · lần thử {int(s.attempt)}</span>}</span>
              <span><b className="num">{seconds(s.seconds)}</b>{s.rows !== null && <span className="text-muted-foreground"> · bảng có {int(s.rows)} dòng</span>}</span>
            </p>
            {s.status !== "succeeded" && <p className="mt-1"><Status kind={s.status === "failed" ? "error" : "warning"}>{stepWhy(s)}</Status></p>}
            <div aria-hidden="true" className="relative mt-1.5 h-2 rounded-full bg-muted">
              <div className={cn("grow-x absolute inset-y-0 min-w-1 rounded-full", look(s))} style={{ left: `${(at[i].from / top) * 100}%`, width: `${(s.seconds / top) * 100}%`, "--turn": i } as React.CSSProperties} />
            </div>
          </li>
        ))}
      </ol>
      <div aria-hidden="true" className="num relative mt-3 h-6 border-t text-sm text-muted-foreground">
        {scale.map((v, i) => <span key={v} className={cn("absolute top-1 whitespace-nowrap", i === scale.length - 1 ? "right-0" : i > 0 && "-translate-x-1/2")} style={i === scale.length - 1 ? undefined : { left: `${((v * 60) / top) * 100}%` }}>{int(v)}{i === 0 && " phút"}</span>)}
      </div>
      <p className="note mt-4">
        Thanh đặt theo lúc bước đó chạy; khoảng trống giữa hai thanh là lúc khởi động Spark, ghi lịch sử hoặc chờ thử lại. {paused && "Khoảng nghỉ dài hơn 10 phút được thu ngắn trên trục. "}{passed && "Xanh lục là bước kiểm tra dữ liệu đã đạt. "}{broken && "Đỏ có sọc là bước lỗi hoặc tự dừng. "}
        {none.length > 0 && `Không có ghi nhận của: ${none.map(stepName).join(", ")}. Các bước này không nằm trong lần chạy, hoặc bị ngắt trước khi kịp ghi lại.`}
      </p>
    </Card>
  );
}
