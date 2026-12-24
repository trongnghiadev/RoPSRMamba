"use client";
import { useEffect, useRef, useState } from "react";
import { Problem } from "@/components/Gate";
import { fileUrl, request } from "@/lib/api";
import { pct } from "@/lib/format";
import { type GradCam, type ImageInfo, type Job, jobError } from "@/lib/image";

const WAIT_MS = 1000, TRIES = 90;

/** Ảnh có đường dẫn tạm. Tải hỏng thì xin đường dẫn mới đúng một lần (`renew`), vẫn hỏng thì nói rõ thay cho biểu tượng ảnh hỏng. */
export function Picture({ url, alt, renew }: { url: string | null; alt: string; renew?: () => Promise<string | null> }) {
  const [fresh, setFresh] = useState<string | null>(null);
  const [broken, setBroken] = useState(false);
  const tried = useRef(false);
  if (!url) return <span className="blank">Kho tệp chưa bật nên không có ảnh.</span>;
  if (broken) return <span className="blank">Không tải được ảnh. Ảnh mới nạp có thể chưa được xử lý xong.</span>;
  const failed = async () => {
    const again = !tried.current && renew;
    tried.current = true;
    const next = again ? await again().catch(() => null) : null;
    if (next && next !== (fresh ?? url)) setFresh(next);
    else setBroken(true);
  };
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={fileUrl(fresh ?? url)} alt={alt} onError={failed} />;
}

const alarm = (text: string) => <p role="alert" className="problem"><span aria-hidden="true">⚠</span> {text}</p>;

/** `model`: mô hình của dự đoán đang hiện trên trang. Bản đồ nhiệt của mô hình khác không được đặt cạnh dự đoán đó. */
export function Photo({ id, image, model, simulated }: { id: string; image: ImageInfo; model: string | null; simulated: boolean }) {
  const [cam, setCam] = useState<GradCam | null>(null);
  const [heat, setHeat] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<React.ReactNode>(null);
  const alive = useRef(new AbortController());
  const wanted = useRef(false);          // bấm "Ảnh" trong lúc chờ thì không tự nhảy sang bản đồ

  useEffect(() => {
    const stop = (alive.current = new AbortController());
    return () => stop.abort();
  }, []);

  const read = () => request<GradCam>(`/images/${id}/gradcam`, { signal: alive.current.signal });
  const other = (version: string) => version !== model;
  const CHANGED = "Mô hình đang dùng vừa được đổi, nên dự đoán trên trang không còn mới. Tải lại trang để xem dự đoán và Grad-CAM của cùng một mô hình.";

  function plain() {
    wanted.current = false;
    setHeat(false);
  }

  async function show() {
    wanted.current = true;
    if (cam) return setHeat(true);
    if (busy) return;
    const { signal } = alive.current;
    setBusy(true);
    setError(null);
    try {
      const asked = await request<{ ready: boolean; job_id: string | null; model_version: string }>(`/images/${id}/gradcam`, { method: "POST", signal });
      if (other(asked.model_version)) return setError(alarm(CHANGED));
      for (let i = 0; !asked.ready; i++) {
        const job = await request<Job>(`/jobs/${asked.job_id}`, { signal });
        if (job.status === "succeeded") break;
        if (job.status === "failed" || job.status === "cancelled") return setError(alarm(jobError(job)));
        if (i >= TRIES) return setError(alarm(`Chưa có kết quả sau ${TRIES} giây. Thử lại sau vài phút.`));
        await new Promise((r) => setTimeout(r, WAIT_MS));
        if (signal.aborted) return;
      }
      const got = await read();
      if (other(got.model_version)) return setError(alarm(CHANGED));
      setCam(got);
      setHeat(wanted.current);
    } catch (e) {
      if (!signal.aborted) setError(<Problem error={e} />);
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  const hot = heat && cam;
  const uncut = image.qc_flags.includes("fov_not_found");
  return (
    <figure className="frame">
      {hot
        ? <Picture key="cam" url={cam.url} alt="Ảnh đáy mắt phủ bản đồ nhiệt Grad-CAM" renew={async () => { const g = await read(); return other(g.model_version) ? null : g.url; }} />
        : <Picture key="plain" url={image.preview} alt="Ảnh đáy mắt sau tiền xử lý" renew={async () => (await request<ImageInfo>(`/images/${id}`, { signal: alive.current.signal })).preview} />}
      <figcaption>
        <div className="switch" role="group" aria-label="Cách xem ảnh">
          <button type="button" aria-pressed={!heat} onClick={plain}>Ảnh</button>
          <button type="button" aria-pressed={heat} aria-disabled={busy} disabled={!model} onClick={show}>{busy ? "Đang tính…" : "Grad-CAM"}</button>
        </div>
        {error}
        <p className="muted" role="status">
          {busy ? "Đang tính bản đồ nhiệt, thường mất vài giây."
            : hot
              ? cam.empty ? "Không có vùng nào đẩy điểm về phía có ROP." : `Màu càng nóng thì vùng đó càng đẩy điểm về phía có ROP. Tỉ phần ủng hộ có ROP: ${pct(cam.share)}; màu nhạt đi khi tỉ phần thấp. Đây là cách mô hình nhìn ảnh, không phải vị trí tổn thương.`
              : image.preview ? `Ảnh đã ${uncut ? "" : "cắt theo vùng nhìn thấy, "}thu về 512 px và cân bằng sáng${model && !simulated ? ", đúng như ảnh đưa vào mô hình" : ""}.` : ""}
        </p>
      </figcaption>
    </figure>
  );
}
