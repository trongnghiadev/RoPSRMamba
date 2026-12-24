"use client";
import { useState } from "react";
import Link from "next/link";
import { domAnimation, LazyMotion, MotionConfig } from "motion/react";
import * as m from "motion/react-m";
import { Pause, Play } from "lucide-react";
import { Tabs } from "radix-ui";
import { cn } from "cn";
import { Loading, Notice } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Bars, Card, DelayScale, Dial, Num, Shares, Tile, Wave } from "@/components/LiveCards";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { clock, dec, int, ticks } from "@/lib/format";
import type { LiveData } from "@/lib/live";
import { delay } from "@/lib/live";
import { usePoll } from "@/lib/poll";

const RANGES = [15, 30, 60];
const TAB = "h-9 rounded-full px-4 text-sm font-medium transition-colors pointer-coarse:h-11 data-[state=active]:bg-nav data-[state=active]:text-nav-foreground data-[state=inactive]:hover:bg-card";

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
  return (
    <LazyMotion features={domAnimation} strict>
      <MotionConfig reducedMotion={still ? "always" : "user"}>
        {error ? <div className="mb-4"><Problem error={error} />{data && <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p>}</div> : null}
        <div className={cn("grid gap-5 md:grid-cols-2 xl:grid-cols-[28fr_44fr_28fr] xl:grid-rows-[auto_1fr] xl:gap-4", still && "still", error ? "opacity-85" : null)}>
          <div className="md:col-span-2 xl:col-span-1">
            <h1 className="!text-[2.25rem] !leading-tight">Phát lại trực tiếp</h1>
            <p className="note mt-1">{at ? <>Cập nhật lúc {clock(at)}{error ? "" : ", đọc lại mỗi 3 giây"}</> : "Đang chờ số liệu"}</p>
          </div>

          <div className={cn("flex min-w-0 flex-col items-center md:col-span-2 xl:col-start-2 xl:row-span-2 xl:row-start-1", busy && "xl:col-span-1")}>
            {!data && !error && <Loading className="h-96 w-full" />}
            {data && t && (
              <>
                <Eye alert={!idle && t.done > 0 && data.drift_now} />
                <div className="relative -mt-10 flex flex-col items-center text-center">
                  {idle
                    ? <Notice className="max-w-xl text-left">Chưa có ảnh nào trong {span} phút qua.{data.waiting > 0 && ` Còn khoảng ${int(data.waiting)} ảnh gửi trước đó đang chờ.`} Chạy <code>python -m services.ropctl replay</code> để phát lại lượt khám.</Notice>
                    : <>
                      <p className="text-6xl leading-none font-medium tracking-tight"><Num value={t.done} still={still} /></p>
                      <p className="mt-1 mb-3">ảnh có dự đoán trong {span} phút</p>
                      {t.done > 0 && <DriftState now={data.drift_now} watched={data.drift_watched} />}
                    </>}
                  <p className="note mt-2">Hình minh họa; điểm sáng báo drift, không chỉ vị trí tổn thương.</p>
                </div>
              </>
            )}
            {busy && (
              <div className="mt-5 grid w-full gap-4 sm:grid-cols-3 xl:mt-auto xl:pt-3">
                <h2 className="sr-only">Kết quả trong {span} phút</h2>
                <Tile turn={3} kind="tile tile-coral" name="Lỗi" about={`trong ${span} phút`} chart={<Bars values={busy.data.minutes.map((r) => r.failed)} />}><Num value={busy.t.failed} still={still} /></Tile>
                <Tile turn={4} kind="tile tile-lavender" name="Dự đoán có ROP" about={`trong ${span} phút`} chart={<Bars values={busy.data.minutes.map((r) => r.rop)} />}><Num value={busy.t.rop} still={still} /></Tile>
                <Tile turn={5} kind="tile tile-cyan" name="Đang chờ" about="ước tính trong một giờ; cột: ảnh gửi vào" chart={<Bars values={busy.data.minutes.map((r) => r.queued)} />}><Num value={busy.data.waiting} still={still} /></Tile>
              </div>
            )}
          </div>

          <div className="flex min-w-0 flex-col gap-5 xl:col-start-1 xl:row-start-2 xl:gap-4">
            {busy && <Pace rows={busy.data.minutes} still={still} />}
            <div className="flex flex-wrap items-center justify-center gap-3 md:flex-1">
              <div role="group" aria-label="Khoảng xem" className="flex items-center gap-3">
                {RANGES.map((n) => (
                  <button key={n} type="button" aria-pressed={n === minutes} onClick={() => setMinutes(n)}
                    className={cn("flex flex-col items-center justify-center rounded-full leading-tight transition-colors", n === minutes ? "size-18 bg-nav text-nav-foreground" : "glass size-16 hover:bg-card")}>
                    <span className="num text-lg font-medium">{n}</span><span className="text-xs">phút</span>
                  </button>
                ))}
              </div>
              <Button variant="ghost" size="icon" className="glass size-11" aria-label={still ? "Bật chuyển động" : "Tạm dừng chuyển động"} title={still ? "Bật chuyển động" : "Tạm dừng chuyển động"} onClick={() => setStill(!still)}>{still ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}</Button>
            </div>
            {busy && (
              <Card turn={1} className="glass">
                <h2 className="mb-4 !text-base">Tỉ lệ trong {span} phút</h2>
                <Shares still={still} rows={[
                  { name: "Dự đoán có ROP", part: busy.t.rop, whole: busy.t.done, fill: "part-lavender" },
                  { name: "Có cờ chất lượng hoặc drift", part: busy.t.low_confidence, whole: busy.t.done, fill: "part-cyan" },
                  { name: "Bị báo drift", part: busy.t.drift, whole: busy.t.done, fill: "part-coral" },
                  { name: "Xử lý lỗi", part: busy.t.failed, whole: busy.t.done + busy.t.failed, fill: "part-coral" },
                ]} />
              </Card>
            )}
          </div>

          {busy && <Side data={busy.data} still={still} />}
          {busy && <p className="note max-w-none md:col-span-2 xl:col-span-3">p50, p95: một nửa và 95% số ảnh có kết quả trong khoảng đó. Độ trễ đo ở nơi chạy suy luận; chi phí là thời gian xử lý, kể cả ảnh lỗi, nhân giá Lambda. Phát lại trên máy thì cả hai không phải số của Lambda.</p>}
        </div>
      </MotionConfig>
    </LazyMotion>
  );
}

/** Nhịp của phút gần nhất đã trọn; phút đang chạy chưa đủ 60 giây nên không so được với các phút khác. */
function Pace({ rows, still }: { rows: LiveData["minutes"]; still: boolean }) {
  const r = rows.at(-2) ?? rows[rows.length - 1];
  const most = Math.max(...rows.map((x) => x.done)), scale = ticks(most), top = scale[scale.length - 1];
  return (
    <Card turn={0} className="glass">
      <h2 className="mb-3 !text-base">Nhịp dự đoán</h2>
      <div className="relative">
        <Dial value={r.done} top={top} label={`${int(r.done)} ảnh một phút, thang từ 0 tới ${int(top)}`} />
        <p className="absolute inset-x-0 bottom-0 text-center text-[2.5rem] leading-none font-medium tracking-tight"><Num value={r.done} still={still} /></p>
      </div>
      <p className="mt-2 text-center text-sm">ảnh trong phút {clock(r.minute)}</p>
      <p className="note text-center">Cao nhất {int(most)} ảnh một phút</p>
    </Card>
  );
}

/** Hình minh họa. Điểm sáng nói về cảnh báo drift của đơn vị, không chỉ vào tổn thương; câu chữ bên dưới nói cùng điều đó. */
function Eye({ alert }: { alert: boolean }) {
  return (
    <m.div aria-hidden="true" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.7, ease: [0.2, 0.8, 0.2, 1] }} className="relative -mt-6 aspect-square w-full max-w-[410px]">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/eye.webp" alt="" width={900} height={900} className="size-full" />
      <div className={cn("hotspot absolute top-[47%] left-[60%] size-[15%]", alert && "alert")} />
    </m.div>
  );
}

function DriftState({ now, watched }: { now: boolean; watched: boolean }) {
  if (now) return <Notice kind="warning" className="w-fit text-left text-sm">Đang có cảnh báo drift: ảnh gần đây khác ảnh dùng để huấn luyện. <Link href="/drift/" className="link">Xem khác ở đâu</Link></Notice>;
  if (watched) return <Notice kind="success" className="w-fit text-left text-sm">Không có cảnh báo drift ở phút gần nhất có dự đoán.</Notice>;
  return <Notice className="w-fit text-left text-sm">Đơn vị này chưa được theo dõi drift, nên ảnh lệch sẽ không được báo.</Notice>;
}

function Side({ data, still }: { data: LiveData; still: boolean }) {
  const { total: t, latency_s: l } = data;
  const ran = t.done + t.failed;          // chi phí gồm cả ảnh lỗi
  const wait = (name: string, about: string, s: number | null, turn: number) => (
    <Tile turn={turn} kind="glass" name={name} about={<span className="text-muted-foreground">{about}</span>} chart={<DelayScale seconds={s} over={l.over_max > 0} />}><span className="text-2xl whitespace-nowrap">{delay(s, l.over_max)}</span></Tile>
  );
  return (
    <div className="flex min-w-0 flex-col gap-5 xl:col-start-3 xl:row-span-2 xl:row-start-1 xl:gap-4">
      <Tabs.Root defaultValue="numbers" className="flex flex-1 flex-col">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2>Vận hành {data.minutes.length} phút</h2>
          <Tabs.List aria-label="Cách xem số vận hành" className="glass flex gap-1 rounded-full p-1"><Tabs.Trigger value="numbers" className={TAB}>Chỉ số</Tabs.Trigger><Tabs.Trigger value="minutes" className={TAB}>Theo phút</Tabs.Trigger></Tabs.List>
        </div>
        <Tabs.Content value="numbers" className="grid flex-1 grid-cols-2 gap-4 data-[state=inactive]:hidden">
          {wait("Độ trễ p50", "một nửa số ảnh", l.p50, 2)}
          <Tile turn={3} kind="tile tile-coral" name="Bị báo drift" about="ảnh có cờ drift" chart={<Bars values={data.minutes.map((r) => r.drift)} />}><Num value={t.drift} still={still} /></Tile>
          <Tile turn={4} kind="tile tile-sky" name="Chi phí ước tính" about={ran > 0 ? `USD, khoảng ${dec((data.cost_usd_estimate / ran) * 1000, 3)} cho 1.000 ảnh` : "USD"}><Num value={data.cost_usd_estimate} show={(n) => dec(n, 4)} still={still} /></Tile>
          {wait("Độ trễ p95", "95% số ảnh", l.p95, 5)}
        </Tabs.Content>
        <Tabs.Content value="minutes" className="data-[state=inactive]:hidden xl:[&_[data-slot=table-container]]:max-h-[21.5rem]">
          <Table label="Số ảnh theo phút" className="[&_td]:!px-2 [&_th]:!px-2">
            <TableHeader><tr><TableHead>Phút</TableHead>{["Gửi vào", "Có dự đoán", "Có ROP", "Có cờ chất lượng hoặc drift", "Lỗi", "Bị báo drift"].map((h) => <TableHead key={h} num>{h}</TableHead>)}</tr></TableHeader>
            <TableBody>{[...data.minutes].reverse().map((r) => <TableRow key={r.minute}><TableCell className="num">{clock(r.minute)}</TableCell>{[r.queued, r.done, r.rop, r.low_confidence, r.failed, r.drift].map((n, i) => <TableCell key={i} num>{int(n)}</TableCell>)}</TableRow>)}</TableBody>
          </Table>
        </Tabs.Content>
      </Tabs.Root>
      <Card turn={6} className="tile-wave"><h2 className="mb-3 !text-base">Ảnh theo phút</h2><Wave rows={data.minutes} /></Card>
    </div>
  );
}
