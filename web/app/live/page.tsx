"use client";
import { useEffect, useState } from "react";
import { Gate, Problem } from "@/components/Gate";
import { MinuteChart } from "@/components/MinuteChart";
import { ApiError, request } from "@/lib/api";
import { clock, dec, int, pct } from "@/lib/format";
import type { LiveData } from "@/lib/live";
import { delay } from "@/lib/live";

export default function Page() {
  return <Gate href="/live/">{(me) => me.org_id ? <Live org={me.org_id} /> : <p>Tài khoản này không thuộc đơn vị nào.</p>}</Gate>;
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
      <h1>Phát lại trực tiếp</h1>
      <div className="filters">
        <label>Khoảng xem{" "}
          <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[15, 30, 60].map((m) => <option key={m} value={m}>{m} phút gần nhất</option>)}
          </select>
        </label>
        {at && <span className="muted">Cập nhật lúc {new Date(at * 1000).toLocaleTimeString("vi-VN")}</span>}
      </div>
      {error ? <><Problem error={error} />{data && <p className="muted">Số bên dưới là lần đọc được gần nhất.</p>}</> : null}
      {!data && !error && <p className="muted">Đang tải…</p>}
      {data && t && (
        <div className={error ? "stale" : undefined}>
          {t.done > 0 && (data.drift_now
            ? <p className="status warn"><span aria-hidden="true">⚠</span> Đang có cảnh báo drift: ảnh gần đây khác ảnh dùng để huấn luyện.</p>
            : data.drift_watched ? <p className="status"><span aria-hidden="true">✓</span> Không có cảnh báo drift ở phút gần nhất có dự đoán.</p>
              : <p className="status">Đơn vị này chưa được theo dõi drift, nên ảnh lệch sẽ không được báo.</p>)}
          <dl className="tiles">
            <div><dt>Ảnh đã có dự đoán</dt><dd>{int(t.done)}</dd></div>
            <div><dt>Dự đoán có ROP</dt><dd>{int(t.rop)}{t.done > 0 && <small> {pct(t.rop / t.done)}</small>}</dd></div>
            <div><dt>Đang chờ (ước tính)</dt><dd>{int(data.waiting)}</dd></div>
            <div><dt>Lỗi</dt><dd>{int(t.failed)}</dd></div>
            <div><dt>Độ trễ p50 / p95</dt><dd><span>{delay(data.latency_s.p50, data.latency_s.over_max)}</span> / <span>{delay(data.latency_s.p95, data.latency_s.over_max)}</span></dd></div>
            <div><dt>Chi phí ước tính</dt><dd>{dec(data.cost_usd_estimate, 4)} <small>USD</small></dd></div>
          </dl>
          <p className="muted">Độ trễ đo ở nơi đang chạy suy luận. Chi phí là thời gian xử lý nhân với giá Lambda. Khi phát lại trên máy, cả hai không phải số của Lambda.</p>
          {idle ? (
            <p>Chưa có ảnh nào trong {minutes} phút qua. Chạy <code>python -m services.ropctl replay</code> để phát lại lượt khám.</p>
          ) : (
            <section>
              <h2>Ảnh có dự đoán mỗi phút</h2>
              <MinuteChart rows={data.minutes} />
              <details>
                <summary>Xem dạng bảng</summary>
                <div className="scroll"><table className="num">
                  <thead><tr><th>Phút</th><th>Gửi vào</th><th>Có dự đoán</th><th>Có ROP</th><th>Có cờ chất lượng hoặc drift</th><th>Lỗi</th><th>Bị báo drift</th></tr></thead>
                  <tbody>{[...data.minutes].reverse().map((m) => <tr key={m.minute}><td>{clock(m.minute)}</td><td>{int(m.queued)}</td><td>{int(m.done)}</td><td>{int(m.rop)}</td><td>{int(m.low_confidence)}</td><td>{int(m.failed)}</td><td>{int(m.drift)}</td></tr>)}</tbody>
                </table></div>
              </details>
            </section>
          )}
        </div>
      )}
    </>
  );
}
