"use client";
import { useEffect, useState } from "react";
import { cn } from "cn";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { MinuteChart } from "@/components/MinuteChart";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, request } from "@/lib/api";
import { clock, dec, int, pct } from "@/lib/format";
import type { LiveData } from "@/lib/live";
import { delay } from "@/lib/live";

export default function Page() {
  return <Gate href="/live/">{(me) => me.org_id ? <Live org={me.org_id} /> : <Notice>Tài khoản này không thuộc đơn vị nào.</Notice>}</Gate>;
}

function Live({ org }: { org: string }) {
  const [minutes, setMinutes] = useState(15);
  const [data, setData] = useState<LiveData | null>(null);
  const [at, setAt] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const stop = new AbortController();
    async function tick() {
      let wait = 3000;
      if (!document.hidden) {
        try {
          const d = await request<LiveData>(`/orgs/${encodeURIComponent(org)}/live?minutes=${minutes}`, { signal: stop.signal });
          if (stop.signal.aborted) return;
          setData(d);
          setAt(Date.now() / 1000);
          setError(null);
        } catch (e) {
          if (stop.signal.aborted) return;
          setError(e);
          wait = e instanceof ApiError && (e.status === 403 || e.status === 401) ? 0 : 10000;
        }
      }
      if (wait) timer = setTimeout(tick, wait);
    }
    tick();
    return () => { stop.abort(); clearTimeout(timer); };
  }, [org, minutes]);

  const t = data?.total;
  const idle = t && t.queued + t.done + t.failed === 0;
  return (
    <>
      <PageHead title="Phát lại trực tiếp" />
      <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex flex-wrap items-center gap-2 text-sm font-medium">Khoảng xem
          <NativeSelect value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[15, 30, 60].map((m) => <option key={m} value={m}>{m} phút gần nhất</option>)}
          </NativeSelect>
        </label>
        {at && <span className="note">Cập nhật lúc {clock(at)}{error ? "" : ", đọc lại mỗi 3 giây"}</span>}
      </div>
      {error ? <div className="mb-6"><Problem error={error} />{data && <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p>}</div> : null}
      {!data && !error && <Loading className="h-96" />}
      {data && t && (
        <div className={cn("space-y-6", error ? "opacity-85" : null)}>
          {t.done > 0 && (data.drift_now
            ? <Notice kind="warning">Đang có cảnh báo drift: ảnh gần đây khác ảnh dùng để huấn luyện.</Notice>
            : data.drift_watched ? <Notice kind="success">Không có cảnh báo drift ở phút gần nhất có dự đoán.</Notice>
              : <Notice>Đơn vị này chưa được theo dõi drift, nên ảnh lệch sẽ không được báo.</Notice>)}
          <dl className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-3">
            <Metric name="Ảnh đã có dự đoán">{int(t.done)}</Metric>
            <Metric name="Dự đoán có ROP">{int(t.rop)}{t.done > 0 && <small> {pct(t.rop / t.done)}</small>}</Metric>
            <Metric name="Đang chờ (ước tính)">{int(data.waiting)}</Metric>
            <Metric name="Lỗi">{int(t.failed)}</Metric>
            <Metric name="Độ trễ p50 / p95"><span className="whitespace-nowrap">{delay(data.latency_s.p50, data.latency_s.over_max)}</span> / <span className="whitespace-nowrap">{delay(data.latency_s.p95, data.latency_s.over_max)}</span></Metric>
            <Metric name="Chi phí ước tính">{dec(data.cost_usd_estimate, 4)} <small>USD</small></Metric>
          </dl>
          <p className="note">p50 và p95: một nửa và 95% số ảnh có kết quả trong khoảng đó. Độ trễ đo ở nơi đang chạy suy luận; chi phí là thời gian xử lý nhân với giá Lambda. Khi phát lại trên máy, cả hai không phải số của Lambda.</p>
          {idle ? (
            <Notice>Chưa có ảnh nào trong {minutes} phút qua. Chạy <code>python -m services.ropctl replay</code> để phát lại lượt khám.</Notice>
          ) : (
            <section>
              <h2 className="mb-3">Ảnh có dự đoán mỗi phút</h2>
              <MinuteChart rows={data.minutes} />
              <details className="mt-3">
                <summary className="link text-sm">Xem dạng bảng</summary>
                <div className="mt-3"><Table label="Số ảnh theo phút">
                  <TableHeader><tr><TableHead>Phút</TableHead>{["Gửi vào", "Có dự đoán", "Có ROP", "Có cờ chất lượng hoặc drift", "Lỗi", "Bị báo drift"].map((h) => <TableHead key={h} num>{h}</TableHead>)}</tr></TableHeader>
                  <TableBody>{[...data.minutes].reverse().map((m) => <TableRow key={m.minute}><TableCell className="num">{clock(m.minute)}</TableCell>{[m.queued, m.done, m.rop, m.low_confidence, m.failed, m.drift].map((n, i) => <TableCell key={i} num>{int(n)}</TableCell>)}</TableRow>)}</TableBody>
                </Table></div>
              </details>
            </section>
          )}
        </div>
      )}
    </>
  );
}

function Metric({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="note">{name}</dt>
      <dd className="num mt-1 text-2xl leading-[1.3] font-semibold [&_small]:text-sm [&_small]:font-normal [&_small]:text-muted-foreground">{children}</dd>
    </div>
  );
}
