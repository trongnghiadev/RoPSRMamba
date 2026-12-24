"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ArrowLeft } from "lucide-react";
import { Fact, Loading, Notice, Origin, PageHead, RopBadge } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Card, CardTitle, Dial } from "@/components/Glass";
import { Photo, Picture } from "@/components/Photo";
import { ApiError } from "@/lib/api";
import { beside, day, dec, pct } from "@/lib/format";
import { flagNames, fullLabel, type Got, imageLabel, type ImageInfo, labelNotes, type Lineage, type Prediction, problemText, ropOf, type Similar, useGet } from "@/lib/image";
import { allowed, PAGES } from "@/lib/pages";

const TIMELINE = PAGES.find((p) => p.href === "/timeline/")!;
const TITLE = "Chi tiết ảnh";
const short = (s: string | null | undefined) => (s ? s.slice(0, 12) : "không ghi");
const noPrediction = (e: unknown) => e instanceof ApiError && e.code === "no_prediction";

export default function Page() {
  return (
    <Gate href="/image/">{(me) => (
      <Suspense fallback={<Loading />}><Pick timeline={allowed(TIMELINE.needs, me.permissions)} user={me.id} /></Suspense>
    )}</Gate>
  );
}

function Pick({ timeline, user }: { timeline: boolean; user: string }) {
  const id = useSearchParams().get("id");
  if (!id) return <><PageHead title={TITLE} /><Notice>Chưa chọn ảnh. Mở một ảnh từ dòng thời gian bệnh nhân hoặc từ trang tải ảnh.</Notice></>;
  return <Detail key={`${user} ${id}`} id={encodeURIComponent(id)} timeline={timeline} />;
}

function Detail({ id, timeline }: { id: string; timeline: boolean }) {
  const image = useGet<ImageInfo>(`/images/${id}`);
  const prediction = useGet<Prediction>(`/images/${id}/prediction`);
  const d = image.data;
  if (image.error) return <><PageHead title={TITLE} /><Problem error={image.error} /></>;
  if (!d) return <><PageHead title={TITLE} /><Loading className="mx-auto aspect-square w-full max-w-[544px]" /></>;
  const flags = flagNames([...d.qc_flags, ...(prediction.data?.flags ?? [])]), notes = labelNotes(d.qc_flags);
  const back = timeline && d.case_id && <Link href={`/timeline/?case=${encodeURIComponent(d.case_id)}`} className="link inline-flex min-h-6 items-center gap-1"><ArrowLeft className="size-4" aria-hidden="true" />Dòng thời gian của bệnh nhân</Link>;
  const why = noPrediction(prediction.error) ? "Cần có dự đoán trước khi tính Grad-CAM." : prediction.error ? "Chưa đọc được dự đoán nên chưa tính được Grad-CAM." : null;
  return (
    <>
      <PageHead title={TITLE} back={back} />
      <div className="grid items-start gap-5 md:grid-cols-[3fr_2fr] xl:grid-cols-[28fr_40fr_32fr] xl:gap-4">
        <Photo id={id} image={d} model={prediction.data?.model_version ?? null} simulated={!!prediction.data?.simulated} why={why} />
        <div className="grid min-w-0 gap-5 xl:order-first xl:gap-4">
          <Result {...prediction} />
          <Card turn={2}><dl className="grid gap-4">
          {flags.length > 0 && <Fact name="Cần lưu ý">{flags.join("; ")}</Fact>}
          <Fact name={d.source === "upload" ? "Nhãn" : "Nhãn của bộ dữ liệu"}>
            <div className="flex flex-wrap items-center gap-2"><RopBadge value={ropOf(d.label)}>{fullLabel(d.label)}</RopBadge>{d.qc_flags.includes("plus_mapping_unverified") && <Origin of="unconfirmed" />}</div>
            {notes.length > 0 && <p className="note mt-1">Lưu ý: {notes.join("; ")}</p>}
          </Fact>
          <Fact name="Mắt">{d.eye === "OD" ? "Phải" : d.eye === "OS" ? "Trái" : "Không ghi"}</Fact>
          <Fact name="Máy chụp">{d.device ?? "Không ghi"}, <span className="whitespace-nowrap">ảnh gốc {d.width} × {d.height} px</span></Fact>
          <Fact name="Nguồn ảnh">{d.source === "upload" ? "Tải lên từ trang web" : `Bộ dữ liệu ${d.source}`}</Fact>
          </dl></Card>
        </div>
        <Card flat turn={3} className="md:col-span-2 xl:col-span-1">
          <h2 className="mb-3">Truy vết dự đoán</h2>
          {prediction.data ? <Trace id={id} /> : prediction.error ? <p className="note">{noPrediction(prediction.error) ? "Cần có dự đoán trước khi truy vết." : "Chưa đọc được dự đoán nên chưa truy vết được."}</p> : <Loading className="h-60" />}
        </Card>
      </div>
      <SimilarImages id={id} />
    </>
  );
}

function Result({ data: p, error }: Got<Prediction>) {
  const score = p?.probs?.ensemble, limit = p?.threshold;
  const has = typeof score === "number", bar = typeof limit === "number";
  const shown = has ? beside(score, limit) : "";
  const marks = p && <>{has && !p.calibrated && <Origin of="uncalibrated" />}{p.simulated && <Origin of="simulated" />}</>;
  return (
    <Card turn={1}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><CardTitle className="!mb-0">Mô hình dự đoán</CardTitle>{p && <RopBadge value={p.pred === "rop"} />}</div>
      {error ? (noPrediction(error) ? <p>Chưa có dự đoán của mô hình đang dùng</p> : <Problem error={error} />) : !p ? <Loading className="h-40" /> : (
        <>
          {has && <Dial value={score} top={1} mark={limit} label={`Điểm có ROP ${shown}${p.calibrated ? "" : ", chưa hiệu chỉnh"}${p.simulated ? ", giả lập" : ""}, thang từ 0 tới 100%${bar ? `, ngưỡng ${pct(limit)}` : ""}`}><span className="num">{shown}</span></Dial>}
          <div className="mt-2 flex flex-wrap items-center justify-center gap-2 empty:hidden">{marks}</div>
          {has && <p className="mt-2 text-center text-sm">điểm có ROP{bar && <>, vạch là ngưỡng <span className="num">{pct(limit)}</span></>}</p>}
          <p className="note mt-1 text-center">{p.model_version}</p>
        </>
      )}
    </Card>
  );
}

function SimilarImages({ id }: { id: string }) {
  const { data, error } = useGet<Similar>(`/images/${id}/similar?k=8`);
  return (
    <Card flat turn={4} className="mt-5 xl:mt-4">
      <h2 className="flex flex-wrap items-center gap-3">Ảnh tương tự trong đơn vị {data?.simulated && <Origin of="simulated" />}</h2>
      <p className="note mt-2 mb-4">Đã bỏ các ảnh biết là của cùng bệnh nhân. Xếp theo độ giống của vector đặc trưng. Giống về hình ảnh không có nghĩa là cùng chẩn đoán.{data?.simulated ? " Vector đang dùng là giả lập." : ""}</p>
      {error ? <Problem error={error} /> : !data ? <Loading className="h-60" text="Đang tìm…" /> : data.results.length === 0 ? <Notice>Không có ảnh nào khác để so.</Notice> : (
        <ul className="grid grid-cols-2 gap-x-4 gap-y-6 text-sm md:grid-cols-4 xl:grid-cols-8">{data.results.map((x) => (
          <li key={x.image_id}>
            <Link href={`/image/?id=${x.image_id}`} className="block rounded-md">
              <span className="mb-2 block aspect-[4/3] w-full overflow-hidden rounded-md bg-photo"><Picture url={x.thumb} alt="" brief /></span>
              <RopBadge value={ropOf(x.label)}>{imageLabel(x.label)}</RopBadge>
              <span className="link mt-1 block">Độ giống <span className="num">{dec(x.score, 3)}</span>{x.duplicate ? ", gần như trùng" : ""}</span>
              <span className="note block">{x.device ?? "không ghi máy chụp"}{x.same_patient === null ? "; không rõ có cùng bệnh nhân" : ""}</span>
            </Link>
          </li>
        ))}</ul>
      )}
    </Card>
  );
}

const Step = ({ name, children }: { name: string; children: React.ReactNode }) => <li className="py-3 last:pb-0"><h3 className="text-sm">{name}</h3><p className="max-w-none text-sm [overflow-wrap:anywhere]">{children}</p></li>;

function Trace({ id }: { id: string }) {
  const { data: t, error } = useGet<Lineage>(`/images/${id}/lineage`);
  return (
    error ? <Problem error={error} /> : !t ? <Loading className="h-60" /> : (
        <>
          {t.complete
            ? <Notice kind="success">Đủ mọi mắt xích từ dự đoán về ảnh gốc.</Notice>
            : <Notice kind="warning"><p>Chuỗi truy vết còn thiếu hoặc không khớp:</p><ul className="list-disc pl-5">{t.problems.map((p) => <li key={p}>{problemText(p)}</li>)}</ul></Notice>}
          <ol className="mt-3 divide-y">
            <Step name="Dự đoán">{t.prediction.created_at ? `Tạo ngày ${day(t.prediction.created_at)}. ` : ""}Tiền xử lý {t.prediction.preprocess_version ?? "không ghi"}, ảnh đưa vào mô hình <code>{short(t.prediction.silver_sha256)}</code>.</Step>
            <Step name="Mô hình">{t.model ? <>{t.model.id}. Tệp <code>{short(t.prediction.onnx_sha256)}</code>, mã huấn luyện <code>{short(t.model.train_code_sha256)}</code>.</> : "Không tìm thấy."}</Step>
            <Step name="Dữ liệu huấn luyện">{t.data_version ? <>{t.data_version.id}. Mã băm <code>{short(t.data_version.checksum)}</code>, cách chia {t.data_version.split_version ?? "không ghi"}, mã nguồn <code>{short(t.data_version.code_commit)}</code>.</> : "Không tìm thấy."}</Step>
            <Step name="Ảnh gốc"><code>{t.image.sha256}</code>, {t.image.source === "upload" ? "tải lên từ trang web" : `bộ ${t.image.source}`}{t.image.ingested_at ? `, nạp ngày ${day(t.image.ingested_at)}` : ""}. {t.image.in_training_set === null ? "Không xác định được ảnh có trong tập huấn luyện hay không." : t.image.in_training_set ? "Ảnh này nằm trong tập huấn luyện, nên dự đoán không cho biết mô hình tốt đến đâu trên ảnh mới." : "Ảnh này không nằm trong tập huấn luyện."}</Step>
          </ol>
        </>
      )
  );
}
