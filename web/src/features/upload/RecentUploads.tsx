import { Link } from "@/components/Link";
import { CircleAlert, CircleCheck, Hourglass } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { alarm, Grid, Stat } from "@/components/Card";
import { Loading, Notice, Status, Segments } from "@/components/Common";
import { Problem } from "@/components/Gate";
import { type Column, DataTable } from "@/components/DataTable";
import { Picture } from "@/components/Photo";
import { Button } from "@/components/ui/button";
import { request } from "@/lib/api";
import { clock, date, int } from "@/lib/format";
import { usePoll } from "@/lib/poll";
import { pending, predictionLook, type Stage, stage, stateLook, type Upload } from "@/lib/upload";

const State = ({ look }: { look: ReturnType<typeof stateLook> | null }) => (look ? <Status kind={look.kind} busy={look.busy}>{look.text}</Status> : <>—</>);

const SHOW: [Stage | "all", string][] = [["all", "Tất cả"], ["wait", "Đang chờ"], ["look", "Cần xem lại"], ["done", "Đã xong"]];

const FRESH = 240_000;          // đường dẫn ảnh sống 5 phút

/** Mỗi lần đọc lại, API ký đường dẫn mới; giữ đường dẫn cũ khi còn hạn để trình duyệt không tải lại ảnh. */
function Thumb({ url }: { url: string | null }) {
  const [kept, keep] = useState({ url, at: Date.now() });
  if (url !== kept.url && (!url || !kept.url || Date.now() - kept.at > FRESH)) keep({ url, at: Date.now() });
  return <span className="block h-14 w-18 overflow-hidden rounded-md bg-photo"><Picture key={kept.url} url={kept.url} alt="" brief /></span>;
}

/** Ảnh người này tải gần đây. Trang tự xin dự đoán lần đầu cho ảnh đã nhận, mỗi ảnh một lần; lỗi thì chờ người dùng bấm. */
export function RecentUploads({ sending, names, hidden, open, cases }: { sending: boolean; names: Record<string, string>; hidden: string[]; open: boolean; cases: boolean }) {
  const [busy, setBusy] = useState(false);
  const [turn, setTurn] = useState(0);
  const [show, setShow] = useState<Stage | "all">("all");
  const { data: all, error } = usePoll<Upload[]>("/uploads", sending || busy ? 3 : 30, turn);
  const data = useMemo(() => all?.filter((u) => u.state !== "waiting" || !hidden.includes(u.upload_id)), [all, hidden]);
  const [failed, setFailed] = useState<{ error: unknown; ids: string[] } | null>(null);
  const asked = useRef(new Set<string>());

  const predict = useCallback(async (ids: string[]) => {
    const keep = (f: { error: unknown; ids: string[] } | null) => f?.ids.filter((i) => !ids.includes(i)) ?? [];
    ids.forEach((i) => asked.current.add(i));
    setFailed((f) => (f && keep(f).length ? { ...f, ids: keep(f) } : null));          // ảnh khác đang lỗi vẫn giữ nút chạy lại
    setBusy(true);
    try {
      for (let i = 0; i < ids.length; i += 20)
        await request("/uploads/predict", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ upload_ids: ids.slice(i, i + 20) }) });
    } catch (e) {
      setFailed((f) => ({ error: e, ids: [...keep(f), ...ids] }));
    }
    setTurn((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!data) return;
    data.forEach((u) => { if (u.prediction !== "none") asked.current.delete(u.upload_id); });          // đổi mô hình thì ảnh lại thành chưa chạy
    const fresh = data.filter((u) => u.prediction === "none" && !asked.current.has(u.upload_id)).map((u) => u.upload_id);
    if (fresh.length) predict(fresh);
    else setBusy(data.some(pending));
  }, [data, predict]);

  const running = data?.filter(pending).length ?? 0, idle = (data?.filter((u) => stage(u) === "wait").length ?? 0) - running;
  const count = (s: Stage) => data?.filter((u) => stage(u) === s).length ?? 0;
  const rows = data?.filter((u) => show === "all" || stage(u) === show) ?? [];
  const columns: Column<Upload>[] = [
    { id: "image", header: "Ảnh", cell: ({ row: { original: u } }) => <><Thumb url={u.thumb} />{names[u.upload_id] && <span className="note mt-1 block max-w-40 [overflow-wrap:anywhere]">{names[u.upload_id]}</span>}</> },
    { id: "state", header: "Nhận ảnh", meta: { className: "min-w-36" }, accessorFn: (u) => stateLook(u).text, cell: ({ row }) => <State look={stateLook(row.original)} /> },
    { id: "prediction", header: "Dự đoán", meta: { className: "min-w-44" }, accessorFn: (u) => predictionLook(u)?.text, cell: ({ row }) => <State look={predictionLook(row.original)} /> },
    { id: "at", header: "Tải lúc", meta: { className: "num min-w-28" }, accessorFn: (u) => u.at, cell: ({ row: { original: u } }) => `${date(u.at)}, ${clock(u.at)}` },
    ...(cases ? [
      { id: "case", header: "Ca khám", meta: { className: "whitespace-nowrap" }, accessorFn: (u) => u.case_code ?? undefined, cell: ({ row }) => row.original.case_code ?? "Chưa gán" },
      { id: "eye", header: "Mắt", meta: { className: "whitespace-nowrap" }, accessorFn: (u) => u.eye ?? undefined, cell: ({ row: { original: u } }) => u.eye === "OD" ? "Phải" : u.eye === "OS" ? "Trái" : "Không ghi" },
    ] satisfies Column<Upload>[] : []),
    { id: "do", header: "Thao tác", meta: { hideName: true, className: "text-right whitespace-nowrap" }, cell: ({ row: { original: u } }) => <>
      {u.prediction === "failed" && <Button variant="outline" size="sm" className="mr-3" aria-label={`Chạy lại dự đoán cho ảnh tải lúc ${clock(u.at)}`} onClick={() => predict([u.upload_id])}>Chạy lại</Button>}
      {open && u.state === "ready" && <Link href={`/image/?id=${u.image_id}`} className="link">Xem ảnh</Link>}</> },
  ];
  return (
    <section aria-labelledby="recent" className="mt-8 space-y-4">
      <h2 id="recent">Ảnh bạn đã tải gần đây</h2>
      {error ? <><Problem error={error} />{data && <p>Bảng bên dưới là lần đọc được gần nhất.</p>}</> : null}
      {failed ? <div className="space-y-2"><Problem error={failed.error} /><p>Ảnh đã nhận nhưng chưa có dự đoán. <Button variant="outline" onClick={() => predict(failed.ids)}>Chạy dự đoán lại</Button></p></div> : null}
      {!data && !error && <Loading className="h-40" />}
      {data?.length === 0 && <Notice>Bạn chưa tải ảnh nào trong 30 ngày qua. Ảnh gửi ở phần trên sẽ hiện ở đây.</Notice>}
      {data && data.length > 0 && (
        <div className={error ? "space-y-4 opacity-85" : "space-y-4"}>
          <Grid>
            <Stat tone="flow" name="Đang chờ" icon={Hourglass} value={int(count("wait"))} unit={`trên ${int(data.length)} ảnh, chưa có dự đoán`} />
            <Stat tone={alarm(count("look"), count("done") > 0)} name="Cần xem lại" icon={CircleAlert} value={int(count("look"))} unit="ảnh không nhận được, bị loại hoặc chạy lỗi" />
            <Stat tone="model" name="Đã xong" icon={CircleCheck} value={int(count("done"))} unit="ảnh đã có dự đoán, trong bảng bên dưới" />
          </Grid>
          <p role="status">{[running && `${running} ảnh đang được xử lý.`, idle && `${idle} ảnh đã nhận nhưng chưa chạy dự đoán.`].filter(Boolean).join(" ") || "Không có ảnh nào đang chờ xử lý."}</p>
          <p className="note">Gồm 100 ảnh mới nhất trong 30 ngày qua và các ảnh cũ hơn chưa có dự đoán. Đóng trang sớm thì ảnh chưa có dự đoán sẽ chạy ở lần mở sau.</p>
          <Segments aria-label="Lọc ảnh theo tình trạng">{SHOW.map(([k, name]) => (
            <Button key={k} variant="segment" size="segment" aria-pressed={show === k} onClick={() => setShow(k)}>{name}</Button>
          ))}</Segments>
          {rows.length ? <DataTable label="Ảnh đã tải" data={rows} rowId={(u) => u.upload_id} columns={columns} /> : <Notice>Không có ảnh nào trong nhóm này.</Notice>}
        </div>
      )}
    </section>
  );
}
