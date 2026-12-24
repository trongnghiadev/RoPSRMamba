import { useEffect, useState } from "react";
import { request } from "./api";

export type ImageInfo = {
  image_id: string; source: string; device: string | null; eye: string | null; width: number; height: number; case_id: string | null;
  label: { rop_binary: number | null; rop_stage: number | null; aggressive_rop: number | boolean | null; plus_status: string | null; treated: number | boolean | null };
  qc_flags: string[]; preview: string | null;
};
export type Prediction = {
  model_version: string; pred: string; confidence: number | null; probs: Record<string, number>; threshold?: number; calibrated?: boolean; flags?: string[]; simulated?: boolean;
};
export type Similar = {
  backbone_version: string; simulated: boolean;
  results: { image_id: string; score: number; source: string; device: string | null; label: { rop_binary: number | null; rop_stage: number | null }; same_patient: boolean | null; duplicate: boolean; thumb: string | null }[];
};
export type GradCam = { url: string; model_version: string; share: number; peak: number; empty: boolean };
export type Job = { status: string; error: string | null; results?: { image_id: string; error: string | null }[] };
export type Lineage = {
  complete: boolean; problems: string[];
  prediction: { id: string; onnx_sha256: string | null; preprocess_version: string | null; silver_sha256: string | null; created_at: string | null };
  model: { id: string; status: string; train_code_sha256: string | null; data_version: string | null } | null;
  data_version: { id: string; checksum: string | null; split_version: string | null; code_commit: string | null; manifest_snapshot: string } | null;
  image: { sha256: string; source: string; ingested_at: string | null; split: string | null; in_training_set: boolean | null; current_label_mapping_version: string | null };
};

/** 0/1 của nhãn thành đúng/sai; thiếu thì `null`, không được coi là không ROP. */
export const ropOf = (l: { rop_binary: number | null }): boolean | null => (l.rop_binary === null || l.rop_binary === undefined ? null : !!l.rop_binary);

export function imageLabel(l: { rop_binary: number | null; rop_stage: number | null }) {
  const rop = ropOf(l);
  return rop === null ? "Chưa rõ" : !rop ? "Không ROP" : l.rop_stage ? `ROP giai đoạn ${l.rop_stage}` : "Có ROP";
}

export function fullLabel(l: ImageInfo["label"]) {
  return [imageLabel(l), l.aggressive_rop && "thể hung hãn", l.plus_status === "plus" && "plus", l.plus_status === "pre-plus" && "pre-plus", l.treated && "đã điều trị"].filter(Boolean).join(", ");
}

const FLAGS: Record<string, string> = { too_dark: "ảnh quá tối", fov_not_found: "không xác định được vùng nhìn thấy của võng mạc", drift: "ảnh gần đây của đơn vị khác với lúc đặt mốc (drift)" };
const LABEL_NOTES: Record<string, string> = {
  plus_mapping_unverified: "mức plus suy ra từ cách chia nhóm của bộ dữ liệu, chưa được xác nhận",
  label_conflict_near_duplicate: "một ảnh gần như trùng có nhãn khác",
};
export const labelNotes = (flags: string[]) => flags.filter((f) => f in LABEL_NOTES).map((f) => LABEL_NOTES[f]);

/** Cờ không có tên tiếng Việt (nhãn, metadata, định dạng) không nói về chất lượng ảnh nên bỏ qua. */
export const flagNames = (flags: string[] = []) => [...new Set(flags)].filter((f) => f in FLAGS).map((f) => FLAGS[f]);

const PROBLEMS: Record<string, string> = {
  simulated_prediction: "Đây là dự đoán giả lập, không do mô hình nào tính ra.",
  model_not_found: "Không còn bản ghi của mô hình.",
  model_file_mismatch: "Tệp mô hình đã đăng ký khác tệp đã tạo ra dự đoán.",
  data_version_mismatch: "Dự đoán và mô hình ghi hai phiên bản dữ liệu khác nhau.",
  preprocess_version_mismatch: "Dự đoán và mô hình ghi hai phiên bản tiền xử lý khác nhau.",
  training_code_unknown: "Không biết mã huấn luyện của mô hình.",
  input_checksum_unknown: "Không có mã băm của ảnh sau tiền xử lý.",
  data_version_not_found: "Không có bản ghi của phiên bản dữ liệu.",
  training_preprocess_mismatch: "Mô hình và dữ liệu huấn luyện dùng hai phiên bản tiền xử lý khác nhau.",
  data_checksum_unknown: "Phiên bản dữ liệu không có mã băm.",
  data_code_unknown: "Không biết mã đã tạo ra phiên bản dữ liệu.",
};
export const problemText = (p: string) => PROBLEMS[p] ?? p;

const JOB_ERRORS: Record<string, string> = {
  prediction_mismatch: "Tính lại không khớp với dự đoán đã lưu, nên không dùng kết quả này.",
  image_not_available: "Ảnh không còn dùng được.",
  no_prediction: "Ảnh chưa có dự đoán của mô hình này.",
};
export function jobError(j: Job) {
  const code = j.results?.find((r) => r.error)?.error ?? j.error ?? "";
  return JOB_ERRORS[code] ?? "Không tính được Grad-CAM cho ảnh này. Xem nhật ký của API.";
}

export type Got<T> = { data: T | null; error: unknown };

/** GET một lần khi mở; mỗi phần của trang tự báo lỗi của mình. */
export function useGet<T>(path: string): Got<T> {
  const [got, set] = useState<Got<T>>({ data: null, error: null });
  useEffect(() => {
    const stop = new AbortController();
    set({ data: null, error: null });
    request<T>(path, { signal: stop.signal })
      .then((data) => { if (!stop.signal.aborted) set({ data, error: null }); })
      .catch((error) => { if (!stop.signal.aborted) set({ data: null, error }); });
    return () => stop.abort();
  }, [path]);
  return got;
}
