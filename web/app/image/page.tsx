"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ArrowLeft } from "lucide-react";
import { Loading, Notice, Origin, PageHead, RopBadge } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Photo, Picture } from "@/components/Photo";
import { ApiError } from "@/lib/api";
import { day, dec, pct } from "@/lib/format";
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
  if (!d) return <><PageHead title={TITLE} /><Loading className="aspect-square w-full max-w-[512px]" /></>;
  const flags = flagNames([...d.qc_flags, ...(prediction.data?.flags ?? [])]), notes = labelNotes(d.qc_flags);
  const back = timeline && d.case_id && <Link href={`/timeline/?case=${encodeURIComponent(d.case_id)}`} className="link inline-flex min-h-6 items-center gap-1"><ArrowLeft className="size-4" aria-hidden="true" />Dòng thời gian của bệnh nhân</Link>;
  const why = noPrediction(prediction.error) ? "Cần có dự đoán trước khi tính Grad-CAM." : prediction.error ? "Chưa đọc được dự đoán nên chưa tính được Grad-CAM." : null;
  return (
    <>
      <PageHead title={TITLE} back={back} />
      <div className="grid items-start gap-6 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:grid-cols-[minmax(0,512px)_minmax(0,1fr)] lg:gap-8">
        <Photo id={id} image={d} model={prediction.data?.model_version ?? null} simulated={!!prediction.data?.simulated} why={why} />
        <dl className="space-y-4">
          <Result {...prediction} />
          {flags.length > 0 && <Fact name="Cần lưu ý">{flags.join("; ")}</Fact>}
          <Fact name={d.source === "upload" ? "Nhãn" : "Nhãn của bộ dữ liệu"}>
            <div className="flex flex-wrap items-center gap-2"><RopBadge value={ropOf(d.label)}>{fullLabel(d.label)}</RopBadge>{d.qc_flags.includes("plus_mapping_unverified") && <Origin of="unconfirmed" />}</div>
            {notes.length > 0 && <p className="note mt-1">Lưu ý: {notes.join("; ")}</p>}
          </Fact>
          <Fact name="Mắt">{d.eye === "OD" ? "Phải" : d.eye === "OS" ? "Trái" : "Không ghi"}</Fact>
          <Fact name="Máy chụp">{d.device ?? "Không ghi"}, <span className="whitespace-nowrap">ảnh gốc {d.width} × {d.height} px</span></Fact>
          <Fact name="Nguồn ảnh">{d.source === "upload" ? "Tải lên từ trang web" : `Bộ dữ liệu ${d.source}`}</Fact>
        </dl>
      </div>
      <SimilarImages id={id} />
      {prediction.data && <Trace id={id} />}
    </>
  );
}

const Fact = ({ name, children }: { name: string; children: React.ReactNode }) => <div><dt className="note mb-1">{name}</dt><dd>{children}</dd></div>;

function Result({ data: p, error }: Got<Prediction>) {
  const name = "Mô hình dự đoán";
  if (error) return <Fact name={name}>{noPrediction(error) ? "Chưa có dự đoán của mô hình đang dùng" : <Problem error={error} />}</Fact>;
  if (!p) return <Fact name={name}><Loading className="h-16 max-w-xs" /></Fact>;
  return (
    <Fact name={name}>
      <div className="flex flex-wrap items-center gap-2"><RopBadge value={p.pred === "rop"} />{p.simulated && <Origin of="simulated" />}</div>
      {typeof p.probs?.ensemble === "number" && (
        <p className="mt-2 flex flex-wrap items-center gap-2"><span>Điểm có ROP <span className="num font-semibold">{pct(p.probs.ensemble)}</span>{typeof p.threshold === "number" && <>, ngưỡng <span className="num">{pct(p.threshold)}</span></>}</span>{!p.calibrated && <Origin of="uncalibrated" />}</p>
      )}
      <p className="note mt-1">{p.model_version}</p>
    </Fact>
  );
}

function SimilarImages({ id }: { id: string }) {
  const { data, error } = useGet<Similar>(`/images/${id}/similar?k=8`);
  return (
    <section className="mt-10">
      <h2 className="flex flex-wrap items-center gap-3">Ảnh tương tự trong đơn vị {data?.simulated && <Origin of="simulated" />}</h2>
      <p className="note mt-2 mb-4">Đã bỏ các ảnh biết là của cùng bệnh nhân. Xếp theo độ giống của vector đặc trưng. Giống về hình ảnh không có nghĩa là cùng chẩn đoán.{data?.simulated ? " Vector đang dùng là giả lập." : ""}</p>
      {error ? <Problem error={error} /> : !data ? <Loading className="h-60" text="Đang tìm…" /> : data.results.length === 0 ? <Notice>Không có ảnh nào khác để so.</Notice> : (
        <ul className="grid grid-cols-2 gap-x-4 gap-y-6 text-sm md:grid-cols-4">{data.results.map((x) => (
          <li key={x.image_id}>
            <Link href={`/image/?id=${x.image_id}`} className="group block rounded-md">
              <span className="mb-2 block aspect-[4/3] w-full overflow-hidden rounded-md bg-photo"><Picture url={x.thumb} alt="" brief /></span>
              <RopBadge value={ropOf(x.label)}>{imageLabel(x.label)}</RopBadge>
              <span className="link mt-1 block">Độ giống <span className="num">{dec(x.score, 3)}</span>{x.duplicate ? ", gần như trùng" : ""}</span>
              <span className="note block">{x.device ?? "không ghi máy chụp"}{x.same_patient === null ? "; không rõ có cùng bệnh nhân" : ""}</span>
            </Link>
          </li>
        ))}</ul>
      )}
    </section>
  );
}

const Step = ({ name, children }: { name: string; children: React.ReactNode }) => <li className="py-3"><h3>{name}</h3><p className="max-w-none text-sm [overflow-wrap:anywhere]">{children}</p></li>;

function Trace({ id }: { id: string }) {
  const { data: t, error } = useGet<Lineage>(`/images/${id}/lineage`);
  return (
    <section className="mt-10">
      <h2 className="mb-3">Truy vết dự đoán</h2>
      {error ? <Problem error={error} /> : !t ? <Loading className="h-60" /> : (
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
      )}
    </section>
  );
}
