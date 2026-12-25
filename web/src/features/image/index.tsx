import { Link } from "@/components/Link";
import { useSearch } from "@tanstack/react-router";
import { ArrowLeft, CircleCheck, TriangleAlert } from "lucide-react";
import { cn } from "cn";
import { Fact, Loading, Notice, Origin, PageHead, Rop } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Card, CardHead, Dial } from "@/components/Card";
import { Photo, PHOTO_WIDTH, Picture } from "@/components/Photo";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { bar, beside, day, dec } from "@/lib/format";
import { flagNames, fullLabel, type Got, imageLabel, type ImageInfo, labelNotes, type Lineage, type Prediction, problemText, ropOf, type Similar, useGet } from "@/lib/image";
import { allowed, PAGES } from "@/lib/pages";

const TIMELINE = PAGES.find((p) => p.href === "/timeline/")!;
const TITLE = "Chi tiết ảnh";
const short = (s: string | null | undefined) => (s ? s.slice(0, 12) : "không ghi");
const noPrediction = (e: unknown) => e instanceof ApiError && e.code === "no_prediction";

export default function Page() {
  return (
    <Gate href="/image/">{(me) => <Pick timeline={allowed(TIMELINE.needs, me.permissions)} user={me.id} />}</Gate>
  );
}

function Pick({ timeline, user }: { timeline: boolean; user: string }) {
  const { id } = useSearch({ strict: false }) as { id?: string };
  if (!id) return <><PageHead title={TITLE} /><Notice>Chưa chọn ảnh. Mở một ảnh từ trang tra cứu ảnh, dòng thời gian bệnh nhân hoặc trang tải ảnh.</Notice></>;
  return <Detail key={`${user} ${id}`} id={encodeURIComponent(id)} timeline={timeline} />;
}

const COLUMNS = "grid items-start gap-4 @2xl/content:grid-cols-[55fr_45fr] @min-[54rem]/content:grid-cols-[45fr_55fr]";

/** Khung chờ gần cao bằng trang thật, để chân trang không hiện ra rồi bị đẩy đi khi dữ liệu về. */
const Waiting = () => (
  <div role="status">
    <span className="sr-only">Đang tải…</span>
    <div className={COLUMNS}>
      <div className={PHOTO_WIDTH}><Skeleton className="aspect-square w-full" /><Skeleton className="mt-3 h-20" /></div>
      <div className="grid gap-4"><Skeleton className="h-52" /><Skeleton className="h-44" /><Skeleton className="h-[30rem]" /></div>
    </div>
    <Skeleton className="mt-4 h-96" />
  </div>
);

function Detail({ id, timeline }: { id: string; timeline: boolean }) {
  const image = useGet<ImageInfo>(`/images/${id}`);
  const prediction = useGet<Prediction>(`/images/${id}/prediction`);
  const d = image.data;
  if (image.error) return <><PageHead title={TITLE} /><Problem error={image.error} /></>;
  if (!d) return <><PageHead title={TITLE} back={timeline && <span aria-hidden="true" className="block h-6" />} /><Waiting /></>;
  const flags = flagNames([...d.qc_flags, ...(prediction.data?.flags ?? [])]), notes = labelNotes(d.qc_flags);
  const back = timeline && d.case_id && <Link href={`/timeline/?case=${encodeURIComponent(d.case_id)}`} className="link inline-flex min-h-6 items-center gap-1"><ArrowLeft className="size-4" aria-hidden="true" />Dòng thời gian của bệnh nhân</Link>;
  const why = noPrediction(prediction.error) ? "Cần có dự đoán trước khi tính Grad-CAM." : prediction.error ? "Chưa đọc được dự đoán nên chưa tính được Grad-CAM." : null;
  return (
    <>
      <PageHead title={TITLE} back={back} />
      <div className={COLUMNS}>
        <Photo id={id} image={d} model={prediction.data?.model_version ?? null} simulated={!!prediction.data?.simulated} why={why} />
        <div className="grid min-w-0 gap-4">
          <Result {...prediction} />
          <Card><dl className="grid gap-x-8 gap-y-5 @xl/content:@max-2xl/content:grid-cols-2 @min-[54rem]/content:grid-cols-2">
            <Fact name={d.source === "upload" ? "Nhãn" : "Nhãn của bộ dữ liệu"}>
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1"><Rop of="label" value={ropOf(d.label)}>{fullLabel(d.label)}</Rop>{d.qc_flags.includes("plus_mapping_unverified") && <Origin of="unconfirmed" />}</div>
              {notes.length > 0 && <p className="note mt-1">Lưu ý: {notes.join("; ")}</p>}
            </Fact>
            <Fact name="Máy chụp">{d.device ?? "Không ghi"}, <span className="whitespace-nowrap">ảnh gốc {d.width} × {d.height} px</span></Fact>
            <Fact name="Mắt">{d.eye === "OD" ? "Phải" : d.eye === "OS" ? "Trái" : "Không ghi"}</Fact>
            <Fact name="Nguồn ảnh">{d.source === "upload" ? "Tải lên từ trang web" : `Bộ dữ liệu ${d.source}`}</Fact>
            {flags.length > 0 && <Fact name="Cần lưu ý">{flags.join("; ")}</Fact>}
          </dl></Card>
          <Card>
            <CardHead title="Truy vết dự đoán" />
            {prediction.data ? <Trace id={id} /> : prediction.error ? <p className="note">{noPrediction(prediction.error) ? "Cần có dự đoán trước khi truy vết." : "Chưa đọc được dự đoán nên chưa truy vết được."}</p> : <Loading className="h-60" />}
          </Card>
        </div>
      </div>
      <SimilarImages id={id} />
    </>
  );
}

function Result({ data: p, error }: Got<Prediction>) {
  const score = p?.probs?.ensemble, limit = p?.threshold;
  const has = typeof score === "number", known = typeof limit === "number";
  const shown = has ? beside(score, limit) : "";
  const marks = p && <>{has && !p.calibrated && <Origin of="uncalibrated" />}{p.simulated && <Origin of="simulated" />}</>;
  return (
    <Card>
      <CardHead title="Mô hình dự đoán" />
      {error ? (noPrediction(error) ? <p>Chưa có dự đoán của mô hình đang dùng</p> : <Problem error={error} />) : !p ? <Loading className="h-40" /> : (
        <div className="grid items-center gap-x-8 gap-y-4 @xl/content:grid-cols-[13rem_1fr] @2xl/content:@max-5xl/content:grid-cols-1">
          {has && (
            <div>
              <Dial value={score} top={1} mark={limit} label={`Điểm có ROP ${shown}${p.calibrated ? "" : ", chưa hiệu chỉnh"}${p.simulated ? ", giả lập" : ""}, thang từ 0 tới 100%${known ? `, ngưỡng ${bar(limit)}` : ""}`}><span className="num">{shown}</span></Dial>
              <p className="mt-1 text-center text-sm">điểm có ROP</p>
              <div className="mt-1 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 empty:hidden">{marks}</div>
            </div>
          )}
          <div className="min-w-0">
            <p className="name mb-1">Kết luận</p>
            <Rop of="prediction" value={p.pred === "rop"} className="text-xl font-semibold" />
            {!has && <span className="ml-3 inline-flex gap-3">{marks}</span>}
            {has && known && <p className="mt-3">{score >= limit ? <>Điểm từ ngưỡng <span className="num">{bar(limit)}</span> trở lên.</> : <>Điểm dưới ngưỡng <span className="num">{bar(limit)}</span>.</>} Vạch trên cung là ngưỡng.</p>}
            <p className="note mt-1 [overflow-wrap:anywhere]">{p.model_version}</p>
          </div>
        </div>
      )}
    </Card>
  );
}

function SimilarImages({ id }: { id: string }) {
  const { data, error } = useGet<Similar>(`/images/${id}/similar?k=8`);
  return (
    <Card className="mt-4">
      <CardHead title={<>Ảnh tương tự trong đơn vị {data?.simulated && <Origin of="simulated" />}</>} about={<>Đã bỏ các ảnh biết là của cùng bệnh nhân. Xếp theo độ giống của vector đặc trưng. Giống về hình ảnh không có nghĩa là cùng chẩn đoán.{data?.simulated ? " Vector đang dùng là giả lập." : ""}</>} />
      {error ? <Problem error={error} /> : !data ? <Loading className="h-60" text="Đang tìm…" /> : data.results.length === 0 ? <Notice>Không có ảnh nào khác để so.</Notice> : (
        <ul className="grid grid-cols-2 gap-3 text-sm @2xl/content:grid-cols-4 @2xl/content:gap-4">{data.results.map((x) => (
          <li key={x.image_id}>
            <Link href={`/image/?id=${x.image_id}`} className="block h-full rounded-lg border p-2 pb-3 transition-colors hover:border-input">
              <span className="mb-3 block aspect-[4/3] w-full overflow-hidden rounded-md bg-photo"><Picture url={x.thumb} alt="" brief /></span>
              <Rop of="label" value={ropOf(x.label)}>{imageLabel(x.label)}</Rop>
              <span className="mt-1 block">Độ giống <span className="num">{dec(x.score, 3)}</span>{x.duplicate ? ", gần như trùng" : ""}</span>
              <span className="note block">{x.device ?? "không ghi máy chụp"}{x.same_patient === null ? "; không rõ có cùng bệnh nhân" : ""}</span>
            </Link>
          </li>
        ))}</ul>
      )}
    </Card>
  );
}

/** Mỗi điều thiếu nằm ở mắt xích nào của chuỗi. Mã chưa biết thì nêu ở đầu. */
const LINKS = ["Dự đoán", "Mô hình", "Dữ liệu huấn luyện", "Ảnh gốc"];
const WHERE: Record<string, number> = {
  simulated_prediction: 0, input_checksum_unknown: 0, model_not_found: 1, model_file_mismatch: 1, preprocess_version_mismatch: 1, training_code_unknown: 1,
  data_version_mismatch: 2, data_version_not_found: 2, training_preprocess_mismatch: 2, data_checksum_unknown: 2, data_code_unknown: 2,
};

function Joint({ name, problems, last = false, children }: { name: string; problems: string[]; last?: boolean; children: React.ReactNode }) {
  const bad = problems.length > 0, Icon = bad ? TriangleAlert : CircleCheck;
  return (
    <li className={cn("relative pb-5 pl-9", last && "pb-0")}>
      {!last && <span aria-hidden="true" className={cn("absolute top-6 bottom-0 left-[9px] border-l-2 border-input", bad && "border-dashed")} />}
      <Icon aria-hidden="true" className={cn("absolute top-0.5 left-0 size-5", bad ? "text-warning" : "text-success")} />
      <h3>{name}<span className="sr-only">{bad ? ": thiếu hoặc không khớp" : ": đủ"}</span></h3>
      {problems.map((p) => <p key={p} className="text-sm font-medium">{problemText(p)}</p>)}
      <p className="text-sm [overflow-wrap:anywhere]">{children}</p>
    </li>
  );
}

const Code = ({ name, children }: { name: string; children: React.ReactNode }) => <div className="min-w-0"><dt className="note">{name}</dt><dd className="text-sm"><code>{children}</code></dd></div>;

function Trace({ id }: { id: string }) {
  const { data: t, error } = useGet<Lineage>(`/images/${id}/lineage`);
  if (error) return <Problem error={error} />;
  if (!t) return <Loading className="h-60" />;
  const at = (i: number) => t.problems.filter((p) => WHERE[p] === i), stray = t.problems.filter((p) => !(p in WHERE));
  const broken = LINKS.filter((_, i) => at(i).length > 0).map((n) => n.toLowerCase());
  const seen = t.image.in_training_set;
  return (
    <>
      {t.complete
        ? <Notice kind="success">Đủ mọi mắt xích từ dự đoán về ảnh gốc.</Notice>
        : <Notice kind="warning">Chuỗi truy vết còn thiếu hoặc không khớp{broken.length > 0 && ` ở ${broken.join(", ")}`}.{stray.map((p) => ` ${problemText(p)}`)}</Notice>}
      <ol className="mt-5">
        <Joint name={LINKS[0]} problems={at(0)}>{t.prediction.created_at ? `Tạo ngày ${day(t.prediction.created_at)}.` : "Không ghi ngày tạo."}</Joint>
        <Joint name={LINKS[1]} problems={at(1)}>{t.model ? t.model.id : at(1).length ? "" : "Không tìm thấy."}</Joint>
        <Joint name={LINKS[2]} problems={at(2)}>{t.data_version ? t.data_version.id : at(2).length ? "" : "Không tìm thấy."}</Joint>
        <Joint name={LINKS[3]} problems={at(3)} last>{t.image.source === "upload" ? "Tải lên từ trang web" : `Bộ ${t.image.source}`}{t.image.ingested_at ? `, nạp ngày ${day(t.image.ingested_at)}` : ""}. {seen === null ? "Không xác định được ảnh có trong tập huấn luyện hay không." : seen ? "Ảnh này nằm trong tập huấn luyện, nên dự đoán không cho biết mô hình tốt đến đâu trên ảnh mới." : "Ảnh này không nằm trong tập huấn luyện."}</Joint>
      </ol>
      <details className="mt-4">
        <summary className="link text-sm">Mã băm và phiên bản</summary>
        <dl className="mt-3 grid gap-x-8 gap-y-3 @xl/content:grid-cols-2">
          <Code name="Phiên bản tiền xử lý">{t.prediction.preprocess_version ?? "không ghi"}</Code>
          <Code name="Ảnh đưa vào mô hình">{short(t.prediction.silver_sha256)}</Code>
          <Code name="Tệp mô hình">{short(t.prediction.onnx_sha256)}</Code>
          {t.model && <Code name="Mã huấn luyện">{short(t.model.train_code_sha256)}</Code>}
          {t.data_version && <><Code name="Dữ liệu huấn luyện">{short(t.data_version.checksum)}</Code><Code name="Cách chia">{t.data_version.split_version ?? "không ghi"}</Code><Code name="Mã tạo dữ liệu">{short(t.data_version.code_commit)}</Code></>}
          <div className="min-w-0 @xl/content:col-span-2"><dt className="note">Ảnh gốc</dt><dd className="text-sm"><code>{t.image.sha256}</code></dd></div>
        </dl>
      </details>
    </>
  );
}
