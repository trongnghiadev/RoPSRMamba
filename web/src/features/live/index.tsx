import { useState } from "react";
import { MotionConfig } from "motion/react";
import { Pause, Play } from "lucide-react";
import { Tabs } from "radix-ui";
import { cn } from "cn";
import { Loading, Notice } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Card, CardTitle, Dial, Eye, Num } from "@/components/Glass";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { clock, dec, int, ticks } from "@/lib/format";
import { delay, type LiveData } from "@/lib/live";
import { usePoll } from "@/lib/poll";
import { Bars, DelayScale, Shares, Tile, Wave } from "./LiveCards";

const RANGES = [15, 30, 60];

/** Màu san hô là báo động nên chỉ hiện khi có lỗi hoặc drift thật; bằng 0 thì là thẻ kính như các số khác. */
const alarm = (n: number) => (n > 0 ? "tile tile-coral" : "glass");

export default function Page() {
  return <Gate href="/live/">{(me) => me.org_id ? <Live org={me.org_id} /> : <Notice>Tài khoản này không thuộc đơn vị nào.</Notice>}</Gate>;
}

function Live({ org }: { org: string }) {
  const [minutes, setMinutes] = useState(15);
  const [still, setStill] = useState(false);
  const { data, at, error } = usePoll<LiveData>(`/orgs/${encodeURIComponent(org)}/live?minutes=${minutes}`, 3);
  const t = data?.total;
  const span = data?.minutes.length ?? minutes;          // khoảng của số đang hiện; khi vừa đổi khoảng thì số cũ còn hiện tới lần đọc sau
  const idle = !!t && t.queued + t.done + t.failed === 0;
  const busy = data && t && !idle ? { data, t } : null;
  const freeze = still ? "Bật chuyển động" : "Tạm dừng chuyển động";
  return (
    <MotionConfig reducedMotion={still ? "always" : "user"}>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h1>Phát lại trực tiếp</h1>
          <p className="note mt-1">{at ? <>Cập nhật lúc {clock(at)}{error ? "" : ", đọc lại mỗi 3 giây"}</> : "Đang chờ số liệu"}</p>
        </div>
        <div className="flex items-center gap-2">
          <div role="group" aria-label="Khoảng xem" className="flex gap-1 rounded-lg bg-muted p-1">
            {RANGES.map((n) => <Button key={n} variant="segment" size="segment" aria-pressed={n === minutes} onClick={() => setMinutes(n)}>{n} phút</Button>)}
          </div>
          <Button variant="outline" size="icon" aria-label={freeze} title={freeze} onClick={() => setStill(!still)}>{still ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}</Button>
        </div>
      </div>
      {error ? <div className="mb-4"><Problem error={error} />{data && <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p>}</div> : null}
      {!data && !error && <Loading className="h-[32rem] w-full" />}
      {data && t && (
        <div className={cn("space-y-4", still && "still", error ? "opacity-85" : null)}>
          <div className={cn("sea grid gap-4 rounded-xl border p-3 @xl/content:p-4", busy && "@2xl/content:grid-cols-2 @min-[62rem]/content:grid-cols-[27fr_46fr_27fr]")}>
            <div className={cn("flex min-w-0 flex-col items-center", busy && "@2xl/content:col-span-2 @min-[62rem]/content:col-span-1 @min-[62rem]/content:col-start-2 @min-[62rem]/content:row-start-1")}>
              <Eye className="-my-2 max-w-[340px]"><div className={cn("hotspot absolute top-[47%] left-[60%] size-[15%]", !idle && t.done > 0 && data.drift_now && "alert")} /></Eye>
              <div className="relative -mt-6 flex flex-col items-center text-center">
                {idle
                  ? <Notice className="max-w-xl text-left">Chưa có ảnh nào trong {span} phút qua.{data.waiting > 0 && ` Còn khoảng ${int(data.waiting)} ảnh gửi trước đó đang chờ.`} Chạy <code>python -m services.ropctl replay</code> để phát lại lượt khám.</Notice>
                  : <>
                    <p className="text-6xl leading-none font-semibold tracking-tight"><Num value={t.done} still={still} /></p>
                    <p className="mt-1 mb-3">ảnh có dự đoán trong {span} phút</p>
                    {t.done > 0 && <DriftState now={data.drift_now} watched={data.drift_watched} />}
                  </>}
                <p className="note mt-2">Hình minh họa; điểm sáng báo drift, không chỉ vị trí tổn thương.</p>
              </div>
              {busy && (
                <div className="mt-4 grid w-full gap-3 @xl/content:grid-cols-3 @min-[62rem]/content:mt-auto @min-[62rem]/content:pt-4">
                  <h2 className="sr-only">Kết quả trong {span} phút</h2>
                  <Tile turn={3} kind="tile tile-cyan" name="Đang chờ" about="ước tính trong một giờ; cột: ảnh gửi vào" chart={<Bars values={busy.data.minutes.map((r) => r.queued)} />}><Num value={busy.data.waiting} still={still} /></Tile>
                  <Tile turn={4} kind="tile tile-ocean" name="Dự đoán có ROP" about={`trong ${span} phút`} chart={<Bars values={busy.data.minutes.map((r) => r.rop)} />}><Num value={busy.t.rop} still={still} /></Tile>
                  <Tile turn={5} kind={alarm(busy.t.failed)} name="Lỗi" about={`trong ${span} phút`} chart={<Bars values={busy.data.minutes.map((r) => r.failed)} />}><Num value={busy.t.failed} still={still} /></Tile>
                </div>
              )}
            </div>
            {busy && (
              <div className="flex min-w-0 flex-col gap-4 @min-[62rem]/content:col-start-1 @min-[62rem]/content:row-start-1">
                <Pace rows={busy.data.minutes} still={still} />
                <Card turn={1} kind="glass" className="flex flex-1 flex-col">
                  <CardTitle className="mb-4">Tỉ lệ trong {span} phút</CardTitle>
                  <Shares still={still} rows={[
                    { name: "Dự đoán có ROP", part: busy.t.rop, whole: busy.t.done, fill: "part-ocean" },
                    { name: "Có cờ chất lượng hoặc drift", part: busy.t.low_confidence, whole: busy.t.done, fill: "part-cyan" },
                    { name: "Bị báo drift", part: busy.t.drift, whole: busy.t.done, fill: "part-coral" },
                    { name: "Xử lý lỗi", part: busy.t.failed, whole: busy.t.done + busy.t.failed, fill: "part-coral" },
                  ]} />
                </Card>
              </div>
            )}
            {busy && <Speed data={busy.data} still={still} />}
          </div>
          {busy && <ByMinute rows={busy.data.minutes} />}
          {busy && <p className="note max-w-[110ch]">p50, p95: một nửa và 95% số ảnh có kết quả trong khoảng đó. Độ trễ đo ở nơi chạy suy luận; chi phí là thời gian xử lý, kể cả ảnh lỗi, nhân giá Lambda. Phát lại trên máy thì cả hai không phải số của Lambda.</p>}
        </div>
      )}
    </MotionConfig>
  );
}

/** Nhịp của phút gần nhất đã trọn; phút đang chạy chưa đủ 60 giây nên không so được với các phút khác. */
function Pace({ rows, still }: { rows: LiveData["minutes"]; still: boolean }) {
  const r = rows.at(-2) ?? rows[rows.length - 1];
  const most = Math.max(...rows.map((x) => x.done)), scale = ticks(most), top = scale[scale.length - 1];
  return (
    <Card kind="glass">
      <CardTitle>Nhịp dự đoán</CardTitle>
      <Dial value={r.done} top={top} label={`${int(r.done)} ảnh một phút, thang từ 0 tới ${int(top)}`}><Num value={r.done} still={still} /></Dial>
      <p className="mt-2 text-center text-sm">ảnh trong phút {clock(r.minute)}</p>
      <p className="note text-center">Cao nhất {int(most)} ảnh một phút</p>
    </Card>
  );
}

function DriftState({ now, watched }: { now: boolean; watched: boolean }) {
  if (now) return <Notice kind="warning" className="w-fit text-left text-sm">Đang có cảnh báo drift: ảnh gần đây khác ảnh dùng để huấn luyện. <Link href="/drift/" className="link">Xem khác ở đâu</Link></Notice>;
  if (watched) return <Notice kind="success" className="w-fit text-left text-sm">Không có cảnh báo drift ở phút gần nhất có dự đoán.</Notice>;
  return <Notice className="w-fit text-left text-sm">Đơn vị này chưa được theo dõi drift, nên ảnh lệch sẽ không được báo.</Notice>;
}

function Speed({ data, still }: { data: LiveData; still: boolean }) {
  const { total: t, latency_s: l } = data;
  const ran = t.done + t.failed;          // chi phí gồm cả ảnh lỗi
  const wait = (name: string, about: string, s: number | null, turn: number) => (
    <Tile turn={turn} kind="glass" name={name} about={<span className="text-muted-foreground">{about}</span>} chart={<DelayScale seconds={s} over={l.over_max > 0} />}><span className="text-2xl whitespace-nowrap">{delay(s, l.over_max)}</span></Tile>
  );
  return (
    <div className="flex min-w-0 flex-col gap-3 @min-[62rem]/content:col-start-3 @min-[62rem]/content:row-start-1">
      <h2 className="!text-base">Vận hành {data.minutes.length} phút</h2>
      <div className="grid flex-1 grid-cols-2 gap-3 @2xl/content:grid-cols-1">
        {wait("Độ trễ p50", "một nửa số ảnh", l.p50, 2)}
        {wait("Độ trễ p95", "95% số ảnh", l.p95, 3)}
        <Tile turn={4} kind="tile tile-sky" name="Chi phí ước tính" about={ran > 0 ? `USD, khoảng ${dec((data.cost_usd_estimate / ran) * 1000, 3)} cho 1.000 ảnh` : "USD"}><Num value={data.cost_usd_estimate} show={(n) => dec(n, 4)} still={still} /></Tile>
        <Tile turn={5} kind={alarm(t.drift)} name="Bị báo drift" about="ảnh có cờ drift" chart={<Bars values={data.minutes.map((r) => r.drift)} />}><Num value={t.drift} still={still} /></Tile>
      </div>
    </div>
  );
}

const COLUMNS = ["Gửi vào", "Có dự đoán", "Có ROP", "Có cờ chất lượng hoặc drift", "Lỗi", "Bị báo drift"];

/** Cùng một chuỗi số, xem bằng hình hoặc bằng bảng. */
function ByMinute({ rows }: { rows: LiveData["minutes"] }) {
  return (
    <Tabs.Root defaultValue="chart">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2>Ảnh theo phút</h2>
        <Tabs.List aria-label="Cách xem số theo phút" className="flex gap-1 rounded-lg bg-muted p-1"><Tabs.Trigger value="chart" asChild><Button variant="segment" size="segment">Biểu đồ</Button></Tabs.Trigger><Tabs.Trigger value="table" asChild><Button variant="segment" size="segment">Theo phút</Button></Tabs.Trigger></Tabs.List>
      </div>
      <Tabs.Content value="chart" className="data-[state=inactive]:hidden"><Wave rows={rows} /></Tabs.Content>
      <Tabs.Content value="table" className="data-[state=inactive]:hidden">
        <Table label="Số ảnh theo phút">
          <TableHeader><tr><TableHead>Phút</TableHead>{COLUMNS.map((h) => <TableHead key={h} num>{h}</TableHead>)}</tr></TableHeader>
          <TableBody>{[...rows].reverse().map((r) => <TableRow key={r.minute}><TableCell className="num">{clock(r.minute)}</TableCell>{[r.queued, r.done, r.rop, r.low_confidence, r.failed, r.drift].map((n, i) => <TableCell key={i} num>{int(n)}</TableCell>)}</TableRow>)}</TableBody>
        </Table>
      </Tabs.Content>
    </Tabs.Root>
  );
}
