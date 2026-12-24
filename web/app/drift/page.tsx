"use client";
import { useState } from "react";
import { cn } from "cn";
import { Loading, Notice, PageHead } from "@/components/Common";
import { DriftFeature } from "@/components/DriftFeature";
import { Gate, Problem } from "@/components/Gate";
import { Card, CardTitle, Dial, Metric } from "@/components/Glass";
import { NativeSelect } from "@/components/ui/native-select";
import { type DriftData, FEATURES, moment, nameOf, status } from "@/lib/drift";
import { clock, date, int } from "@/lib/format";
import { usePoll } from "@/lib/poll";

export default function Page() {
  return <Gate href="/drift/">{(me) => me.org_id ? <Drift org={me.org_id} /> : <Notice>Tài khoản này không thuộc đơn vị nào.</Notice>}</Gate>;
}

function Drift({ org }: { org: string }) {
  const { data, at, error } = usePoll<DriftData>(`/orgs/${encodeURIComponent(org)}/drift`, 10);
  const [chosen, setChosen] = useState<number | null>(null);         // số thứ tự cửa sổ; null là luôn theo cửa sổ mới nhất
  const d = data?.watched ? data : null;
  const count = d?.windows.length ?? 0, first = d ? d.closed - count + 1 : 1;
  const picked = chosen !== null && chosen >= first && chosen < first + count ? chosen - first : count - 1;
  if (d && chosen !== null && (chosen < first || chosen >= first + count)) setChosen(null);
  const now = d && status(d);
  const unwatched = d ? Object.keys(FEATURES).filter((f) => !(f in d.features)).map((f) => nameOf(f).toLowerCase()) : [];
  return (
    <>
      <PageHead title="Drift ảnh đầu vào" about="So ảnh mới của đơn vị với mốc lấy từ ảnh huấn luyện của chính đơn vị đó. Ảnh khác đi thì dự đoán có thể kém tin cậy hơn, nhưng trang này không đo dự đoán sai bao nhiêu, và thay đổi nhỏ có thể không bị báo." />
      {error ? <div className="mb-6"><Problem error={error} />{data && <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p>}</div> : null}
      {!data && !error && <Loading className="h-96" />}
      {data && !data.watched && <Notice>Chưa có số liệu so sánh: đơn vị chưa có mốc, hoặc chưa có ảnh mới nào được so. Ảnh lệch có thể không được báo.</Notice>}
      {d && now && (
        <div className={cn("space-y-5 xl:space-y-4", error ? "opacity-85" : null)}>
          <Notice kind={now.kind}>{now.text}{now.kind === "warning" && " Dự đoán ghi trong lúc báo có cờ drift. Nên kiểm tra máy chụp và cách chụp; nếu không có gì đổi, có thể mốc so sánh không còn hợp với đơn vị."}</Notice>
          <div className="grid items-start gap-5 xl:grid-cols-[28fr_72fr] xl:grid-rows-[auto_1fr] xl:gap-4">
            <div className="grid min-w-0 gap-4 md:grid-cols-2 xl:grid-cols-1">
              <Card>
                <CardTitle>Cửa sổ đang gom</CardTitle>
                <Dial value={d.images} top={d.window} label={`${int(d.images)} trên ${int(d.window)} ảnh của cửa sổ đang gom`}>{int(d.images)}</Dial>
                <p className="mt-2 text-center text-sm">trên {int(d.window)} ảnh</p>
              </Card>
              <dl className="grid gap-4 sm:grid-cols-2 md:grid-cols-1">
                <Metric turn={1} name="Cửa sổ đã xong">{int(d.closed)}</Metric>
                <Metric turn={2} name="Ảnh gần nhất được so">{clock(d.last)} <small>{date(d.last)}</small></Metric>
              </dl>
            </div>
            <div className="min-w-0 space-y-4 xl:col-start-2 xl:row-span-2 xl:row-start-1">
              {count > 0 && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
                    <label className="flex flex-wrap items-center gap-2 text-sm font-medium">Phân bố ở cửa sổ
                      <NativeSelect value={chosen ?? ""} onChange={(e) => setChosen(e.target.value ? Number(e.target.value) : null)}>
                        <option value="">Mới nhất</option>
                        {d.windows.map((w, i) => <option key={first + i} value={first + i}>{`${first + i}, xong lúc ${moment(w.to)}`}</option>).reverse()}
                      </NativeSelect>
                    </label>
                    <span className="note inline-flex items-center gap-4" aria-hidden="true">
                      <span className="inline-flex items-center gap-2"><span className="h-3 w-5 rounded-r-sm bg-chart-1" />cửa sổ này</span>
                      <span className="inline-flex items-center gap-2"><span className="h-4 w-0.5 bg-foreground" />ảnh huấn luyện</span>
                    </span>
                  </div>
                  {Object.entries(d.features).map(([id, f], i) => <DriftFeature key={id} turn={i + 1} id={id} feature={f} windows={d.windows} first={first} picked={picked} onPick={(i) => setChosen(i === count - 1 ? null : first + i)} />)}
                </>
              )}
            </div>
            <div className="space-y-3">
              <p className="note">Cứ {int(d.window)} ảnh là một cửa sổ. PSI đo hai phân bố lệch nhau bao nhiêu, 0 là giống hệt. Ngưỡng đặt riêng cho từng đơn vị; một đặc trưng vượt ngưỡng ở {d.consecutive} cửa sổ liền nhau thì báo.</p>
              {unwatched.length > 0 && <p className="note">Không theo dõi {unwatched.join(", ")} ở đơn vị này: nếu chỉ thay đổi về mặt đó thì không được báo.</p>}
              {at && !error && <p className="note">Cập nhật lúc {clock(at)}, đọc lại mỗi 10 giây.</p>}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
