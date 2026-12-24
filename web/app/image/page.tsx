"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Gate, Problem } from "@/components/Gate";
import { Photo, Picture } from "@/components/Photo";
import { ApiError } from "@/lib/api";
import { day, dec, pct } from "@/lib/format";
import { flagNames, fullLabel, type Got, imageLabel, type ImageInfo, labelNotes, type Lineage, type Prediction, problemText, type Similar, useGet } from "@/lib/image";
import { allowed, PAGES } from "@/lib/pages";

const TIMELINE = PAGES.find((p) => p.href === "/timeline/")!;
const short = (s: string | null | undefined) => (s ? s.slice(0, 12) : "không ghi");

export default function Page() {
  return (
    <Gate href="/image/">{(me) => (
      <Suspense fallback={<p className="muted">Đang tải…</p>}><Pick timeline={allowed(TIMELINE.needs, me.permissions)} user={me.id} /></Suspense>
    )}</Gate>
  );
}

function Pick({ timeline, user }: { timeline: boolean; user: string }) {
  const id = useSearchParams().get("id");
  if (!id) return <><h1>Chi tiết ảnh</h1><p>Chưa chọn ảnh. Mở một ảnh từ bảng ảnh trong dòng thời gian bệnh nhân.</p></>;
  return <Detail key={`${user} ${id}`} id={encodeURIComponent(id)} timeline={timeline} />;
}

function Detail({ id, timeline }: { id: string; timeline: boolean }) {
  const image = useGet<ImageInfo>(`/images/${id}`);
  const prediction = useGet<Prediction>(`/images/${id}/prediction`);
  const d = image.data;
  if (image.error) return <><h1>Chi tiết ảnh</h1><Problem error={image.error} /></>;
  if (!d) return <><h1>Chi tiết ảnh</h1><p className="muted">Đang tải…</p></>;
  const flags = flagNames([...d.qc_flags, ...(prediction.data?.flags ?? [])]), notes = labelNotes(d.qc_flags);
  return (
    <>
      <h1>Chi tiết ảnh</h1>
      <div className="photo">
        <Photo id={id} image={d} model={prediction.data?.model_version ?? null} simulated={!!prediction.data?.simulated} />
        <dl className="facts">
          <Result {...prediction} />
          {flags.length > 0 && <><dt>Cần lưu ý</dt><dd>{flags.join("; ")}</dd></>}
          <dt>Nhãn của bộ dữ liệu</dt><dd>{fullLabel(d.label)}{notes.length > 0 && <><br /><span className="muted">Lưu ý: {notes.join("; ")}</span></>}</dd>
          <dt>Mắt</dt><dd>{d.eye === "OD" ? "Phải" : d.eye === "OS" ? "Trái" : "Không ghi"}</dd>
          <dt>Máy chụp</dt><dd>{d.device ?? "Không ghi"}, ảnh gốc {d.width} × {d.height}</dd>
          <dt>Bộ dữ liệu</dt><dd>{d.source}</dd>
          {timeline && d.case_id && <><dt>Ca khám</dt><dd><Link href={`/timeline/?case=${encodeURIComponent(d.case_id)}`}>Xem dòng thời gian của bệnh nhân</Link></dd></>}
        </dl>
      </div>
      <SimilarImages id={id} />
      {prediction.data && <Trace id={id} />}
    </>
  );
}

function Result({ data: p, error }: Got<Prediction>) {
  if (error) return <><dt>Dự đoán</dt><dd>{error instanceof ApiError && error.code === "no_prediction" ? "Chưa có dự đoán của mô hình đang dùng" : <Problem error={error} />}</dd></>;
  if (!p) return <><dt>Dự đoán</dt><dd className="muted">Đang tải…</dd></>;
  return (
    <>
      <dt>Dự đoán{p.simulated ? " (giả lập)" : ""}</dt>
      <dd>
        <strong>{p.pred === "rop" ? "Có ROP" : "Không ROP"}</strong><br />
        {typeof p.probs?.ensemble === "number" && <>Điểm có ROP {pct(p.probs.ensemble)}{typeof p.threshold === "number" ? `, ngưỡng ${pct(p.threshold)}` : ""}{p.calibrated ? "" : ", chưa hiệu chỉnh"}<br /></>}
        <span className="muted">{p.model_version}</span>
      </dd>
    </>
  );
}

function SimilarImages({ id }: { id: string }) {
  const { data, error } = useGet<Similar>(`/images/${id}/similar?k=8`);
  return (
    <section>
      <h2>Ảnh tương tự trong đơn vị</h2>
      <p className="muted">Đã bỏ các ảnh biết là của cùng bệnh nhân. Xếp theo độ giống của vector đặc trưng. Giống về hình ảnh không có nghĩa là cùng chẩn đoán.{data?.simulated ? " Vector đang dùng là giả lập." : ""}</p>
      {error ? <Problem error={error} /> : !data ? <p className="muted">Đang tìm…</p> : data.results.length === 0 ? <p>Không có ảnh nào khác để so.</p> : (
        <ul className="similar">{data.results.map((x) => (
          <li key={x.image_id}>
            <Link href={`/image/?id=${x.image_id}`}>
              <Picture url={x.thumb} alt="" />
              <strong>{imageLabel(x.label)}</strong><br />
              Độ giống {dec(x.score, 3)}{x.duplicate ? ", gần như trùng" : ""}<br />
              <span className="muted">{x.device ?? "không ghi máy chụp"}{x.same_patient === null ? "; không rõ có cùng bệnh nhân" : ""}</span>
            </Link>
          </li>
        ))}</ul>
      )}
    </section>
  );
}

function Trace({ id }: { id: string }) {
  const { data: t, error } = useGet<Lineage>(`/images/${id}/lineage`);
  return (
    <section>
      <h2>Truy vết dự đoán</h2>
      {error ? <Problem error={error} /> : !t ? <p className="muted">Đang tải…</p> : (
        <>
          {t.complete
            ? <p className="status"><span aria-hidden="true">✓</span> Đủ mọi mắt xích từ dự đoán về ảnh gốc.</p>
            : <div className="status warn"><p><span aria-hidden="true">⚠</span> Chuỗi truy vết còn thiếu hoặc không khớp:</p><ul>{t.problems.map((p) => <li key={p}>{problemText(p)}</li>)}</ul></div>}
          <ol className="chain">
            <li><h3>Dự đoán</h3><p>{t.prediction.created_at ? `Tạo ngày ${day(t.prediction.created_at)}. ` : ""}Tiền xử lý {t.prediction.preprocess_version ?? "không ghi"}, ảnh đưa vào mô hình <code>{short(t.prediction.silver_sha256)}</code>.</p></li>
            <li><h3>Mô hình</h3><p>{t.model ? <>{t.model.id}. Tệp <code>{short(t.prediction.onnx_sha256)}</code>, mã huấn luyện <code>{short(t.model.train_code_sha256)}</code>.</> : "Không tìm thấy."}</p></li>
            <li><h3>Dữ liệu huấn luyện</h3><p>{t.data_version ? <>{t.data_version.id}. Mã băm <code>{short(t.data_version.checksum)}</code>, cách chia {t.data_version.split_version ?? "không ghi"}, mã nguồn <code>{short(t.data_version.code_commit)}</code>.</> : "Không tìm thấy."}</p></li>
            <li><h3>Ảnh gốc</h3><p><code>{t.image.sha256}</code>, bộ {t.image.source}{t.image.ingested_at ? `, nạp ngày ${day(t.image.ingested_at)}` : ""}. {t.image.in_training_set === null ? "Không xác định được ảnh có trong tập huấn luyện hay không." : t.image.in_training_set ? "Ảnh này nằm trong tập huấn luyện, nên dự đoán không cho biết mô hình tốt đến đâu trên ảnh mới." : "Ảnh này không nằm trong tập huấn luyện."}</p></li>
          </ol>
        </>
      )}
    </section>
  );
}
