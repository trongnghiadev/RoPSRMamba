import { useState } from "react";
import { Clock, Gauge, Images, Layers } from "lucide-react";
import { cn } from "cn";
import { Loading, Notice, PageHead, Status } from "@/components/Common";
import { DriftFeature, Ratios } from "./DriftFeature";
import { Gate, Problem } from "@/components/Gate";
import { Card, Grid, Meter, Stat, TONES, verdict } from "@/components/Card";
import { NativeSelect } from "@/components/ui/native-select";
import { type DriftData, FEATURES, headline, nameOf, ranked, status } from "@/lib/drift";
import { clock, date, int, moment } from "@/lib/format";
import { usePoll } from "@/lib/poll";

export default function Page() {
  return <Gate href="/drift/">{(me) => me.org_id ? <Drift org={me.org_id} /> : <Notice>Tài khoản này không thuộc đơn vị nào.</Notice>}</Gate>;
}

const ADVICE = "Dự đoán ghi trong lúc báo có cờ drift. Nên kiểm tra máy chụp và cách chụp; nếu không có gì đổi, có thể mốc so sánh không còn hợp với đơn vị.";

function Drift({ org }: { org: string }) {
  const { data, at, error } = usePoll<DriftData>(`/orgs/${encodeURIComponent(org)}/drift`, 10);
  const [chosen, setChosen] = useState<number | null>(null);         // số thứ tự cửa sổ; null là luôn theo cửa sổ mới nhất
  const d = data?.watched ? data : null;
  const count = d?.windows.length ?? 0, first = d ? d.closed - count + 1 : 1;
  const picked = chosen !== null && chosen >= first && chosen < first + count ? chosen - first : count - 1;
  if (d && chosen !== null && (chosen < first || chosen >= first + count)) setChosen(null);
  const now = d && status(d);
  const [title, more] = now ? headline(now.text) : ["", ""];
  const order = d ? ranked(d) : [];
  const unwatched = d ? Object.keys(FEATURES).filter((f) => !(f in d.features)).map((f) => nameOf(f).toLowerCase()) : [];
  return (
    <>
      <PageHead title="Drift ảnh đầu vào" about="Ảnh mới của đơn vị có còn giống ảnh đã dùng để huấn luyện không." />
      {error ? <div className="mb-6"><Problem error={error} />{data && <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p>}</div> : null}
      {!data && !error && <Loading className="h-96" />}
      {data && !data.watched && <Notice>Chưa có số liệu so sánh: đơn vị chưa có mốc, hoặc chưa có ảnh mới nào được so. Ảnh lệch có thể không được báo.</Notice>}
      {d && now && (
        <div className={cn("space-y-4", error ? "opacity-85" : null)}>
          <div className={cn("grid gap-4", count > 0 && "@min-[54rem]/content:grid-cols-[42fr_58fr]")}>
            <Card kind={TONES[verdict(now.kind)]}>
              <p className="name flex items-center justify-between gap-3">Kết luận lúc này<Gauge aria-hidden="true" className="size-4" /></p>
              <h2 className="mt-3 max-w-[26ch] !text-xl !leading-snug !font-bold tracking-tight text-balance">{title}</h2>
              <div className="mt-3"><Status kind={now.kind}>{now.kind === "warning" ? "Đang báo" : now.kind === "success" ? "Không báo" : "Chưa kết luận"}</Status></div>
              {more && <p className="mt-4">{more}</p>}
              {now.kind === "warning" && <p className="mt-2">{ADVICE}</p>}
            </Card>
            {count > 0 && <Ratios d={d} order={order} newest={d.closed} />}
          </div>
          <Grid>
            <Stat tone="flow" name="Ảnh đã gom" icon={Images} value={`${int(d.images)} / ${int(d.window)}`} unit="ảnh của cửa sổ đang gom">
              <Meter value={d.images} top={d.window} label={`${int(d.images)} trên ${int(d.window)} ảnh của cửa sổ đang gom`} />
            </Stat>
            <Stat tone="model" name="Cửa sổ đã xong" icon={Layers} value={int(d.closed)} unit={`mỗi cửa sổ ${int(d.window)} ảnh`} />
            <Stat tone="model" name="Lần so cuối" icon={Clock} value={clock(d.last)} unit={date(d.last)} />
          </Grid>
          {count > 0 && (
            <>
              <section aria-label="Cửa sổ đang xem" className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 pt-4">
                <label className="flex flex-wrap items-center gap-2 text-sm font-medium">Phân bố ở cửa sổ
                  <NativeSelect value={chosen ?? ""} onChange={(e) => setChosen(e.target.value ? Number(e.target.value) : null)}>
                    <option value="">Mới nhất</option>
                    {d.windows.map((w, i) => <option key={first + i} value={first + i}>{`${first + i}, xong lúc ${moment(w.to)}`}</option>).reverse()}
                  </NativeSelect>
                </label>
                <p className="note inline-flex flex-wrap items-center gap-x-5 gap-y-1" aria-hidden="true">
                  <span className="inline-flex items-center gap-2"><span className="h-3 w-5 rounded-sm bg-chart-1" />cửa sổ {first + picked}</span>
                  <span className="inline-flex items-center gap-2"><span className="h-4 w-0.5 bg-foreground" />ảnh huấn luyện</span>
                  {order.some((f) => (d.windows[picked].psi[f] ?? 0) > d.features[f].threshold) && <span className="inline-flex items-center gap-2"><span className="h-3 w-5 rounded-sm bg-warning" />phần nhiều hơn, ở đặc trưng vượt ngưỡng</span>}
                </p>
              </section>
              <div className="grid gap-4 @min-[54rem]/content:grid-cols-2">
                {order.map((id, i) => <DriftFeature key={id} id={id} feature={d.features[id]} windows={d.windows} first={first} picked={picked} wide={i === 0 || order.length === 2} onPick={(i) => setChosen(i === count - 1 ? null : first + i)} />)}
              </div>
            </>
          )}
          <div className="grid gap-x-10 gap-y-3 @2xl/content:grid-cols-2">
            <p className="note">Cứ {int(d.window)} ảnh là một cửa sổ. PSI đo hai phân bố lệch nhau bao nhiêu, 0 là giống hệt. Ngưỡng đặt riêng cho từng đơn vị; một đặc trưng vượt ngưỡng ở {d.consecutive} cửa sổ liền nhau thì báo.</p>
            <p className="note">Ảnh khác đi thì dự đoán có thể kém tin cậy hơn, nhưng trang này không đo dự đoán sai bao nhiêu, và thay đổi nhỏ có thể không bị báo.</p>
            {unwatched.length > 0 && <p className="note">Không theo dõi {unwatched.join(", ")} ở đơn vị này: nếu chỉ thay đổi về mặt đó thì không được báo.</p>}
            {at && !error && <p className="note">Cập nhật lúc {clock(at)}, đọc lại mỗi 10 giây.</p>}
          </div>
        </div>
      )}
    </>
  );
}
