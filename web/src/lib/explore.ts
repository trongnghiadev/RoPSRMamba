import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { request } from "./api";
import { int } from "./format";
import type { ImageInfo } from "./image";

export type Shot = {
  image_id: string; source: string; device: string | null; eye: string | null; width: number; height: number; split: string | null; status: string; exclude_reason: string | null;
  label: ImageInfo["label"]; qc_flags: string[]; near: number; exact: number; thumb: string | null;
};
export type Facets = Record<Filter, Record<string, number>>;
export type Summary = { used: number; excluded: number; unknown: number; groups: number };
export type ImagesData = { summary: Summary; page: number; page_size: number; total: number; facets: Facets; rows: Shot[] };
export type Differ = "label" | "split" | "eye" | "patient";
export type GroupsData = { page: number; page_size: number; total: number; differ: Record<Differ, number>; compared: Record<Differ, number>; groups: { differ: Differ[]; unknown: Differ[]; images: Shot[] }[] };

const LABELS: Record<string, string> = {
  rop: "Có ROP", no_rop: "Không ROP", unknown: "Chưa rõ có ROP hay không", stage_1: "Giai đoạn 1", stage_2: "Giai đoạn 2", stage_3: "Giai đoạn 3", stage_4: "Giai đoạn 4", stage_5: "Giai đoạn 5",
  aggressive: "Thể hung hãn", pre_plus: "Pre-plus", plus: "Plus", treated: "Đã điều trị",
};
const SPLITS: Record<string, string> = { train: "Tập huấn luyện", val: "Tập kiểm định", test: "Tập kiểm tra", test_external: "Tập kiểm tra ngoài", none: "Không thuộc tập nào" };
const FLAGS: Record<string, string> = {
  none: "Không có lưu ý", too_dark: "Ảnh quá tối", label_conflict_near_duplicate: "Ảnh gần như trùng mang nhãn khác", label_conflict_exact_duplicate: "Bản sao y hệt mang nhãn khác", cross_patient_duplicate: "Trùng với ảnh của mã bệnh nhân khác",
  plus_mapping_unverified: "Mức plus chưa được xác nhận", held_out_label_code: "Nhãn ghi bệnh khác", no_patient_id: "Không có mã bệnh nhân", metadata_out_of_range: "Số liệu đi kèm nằm ngoài khoảng hợp lý",
  birth_weight_invalid: "Cân nặng lúc sinh không hợp lệ", extension_mismatch_png_as_jpg: "Đuôi tệp ghi jpg nhưng là png", has_exif_device_xml: "Tệp có kèm thông tin máy chụp",
};
const REASONS: Record<string, string> = { held_out_toxoplasma_DG13: "nhãn ghi bệnh khác (toxoplasma), không phải ROP", label_conflict_exact_duplicate: "có bản sao y hệt mang nhãn khác" };

/** Bộ lọc theo thứ tự trên trang. `all`: chữ khi không lọc; bộ lọc tình trạng luôn có một lựa chọn. Các lựa chọn hiện theo thứ tự khai báo, mã lạ xếp sau. */
export const FILTERS = [
  { key: "label", name: "Nhãn", all: "Mọi nhãn", names: LABELS },
  { key: "split", name: "Tập chia", all: "Mọi tập", names: SPLITS },
  { key: "flag", name: "Lưu ý của ảnh", all: "Mọi lưu ý", names: FLAGS },
  { key: "dup", name: "Trùng lặp", all: "Trùng hay không", names: { near: "Gần như trùng ảnh khác", exact: "Có bản sao y hệt" } as Record<string, string> },
  { key: "device", name: "Máy chụp", all: "Mọi máy chụp", names: { none: "Không ghi máy chụp" } as Record<string, string> },
  { key: "source", name: "Nguồn", all: "Mọi nguồn", names: { upload: "Tải lên từ trang web" } as Record<string, string> },
  { key: "status", name: "Tình trạng", all: null, names: { ingested: "Đang dùng", excluded: "Đã loại" } as Record<string, string> },
] as const;
export type Filter = (typeof FILTERS)[number]["key"];
export type Chosen = Partial<Record<Filter, string>>;

/** Bộ lọc và số trang trên địa chỉ. Giá trị lạ của những bộ lọc có danh sách cố định thì bỏ, để địa chỉ gõ sai không thành trang lỗi. */
export function readSearch(s: Record<string, string | undefined>) {
  const chosen: Chosen = {};
  for (const { key, names } of FILTERS) {
    const v = s[key]?.slice(0, key === "device" ? 100 : 60), open = key === "device" || key === "source" || key === "flag";
    if (v && (open || Object.hasOwn(names, v)) && !(key === "status" && v === "ingested")) chosen[key] = v;
  }
  const p = /^\d{1,4}$/.test(s.p ?? "") ? Number(s.p) : 1;
  return { chosen, page: Math.min(1000, Math.max(1, p)) - 1, groups: s.view === "groups" };
}

const of = <T,>(o: Record<string, T>, k: string) => (Object.hasOwn(o, k) ? o[k] : undefined);

/** Các lựa chọn còn ảnh, kèm số ảnh. Lựa chọn đang chọn thì luôn có mặt, kể cả khi còn 0. `stale`: số đếm là của bộ lọc trước nên không hiện. */
export function choices(f: (typeof FILTERS)[number], counts: Record<string, number>, chosen?: string, stale = false) {
  const known = Object.keys(f.names), at = (v: string) => (known.includes(v) ? known.indexOf(v) : known.length);
  const values = [...new Set([...Object.keys(counts).filter((v) => counts[v] > 0), ...(chosen ? [chosen] : [])])].sort((a, b) => at(a) - at(b) || a.localeCompare(b, "vi"));
  return values.map((v) => ({ value: v, text: (of(f.names, v) ?? v) + (stale ? "" : ` (${int(of(counts, v) ?? 0)})`) }));
}

export const splitName = (split: string | null) => of(SPLITS, split ?? "none") ?? split;
export const reasonText = (reason: string | null) => (reason ? (of(REASONS, reason) ?? reason) : "không ghi lý do");
/** Lưu ý đáng nói ngay dưới ảnh. Phần còn lại là về tệp hay số liệu đi kèm, chỉ có ở bộ lọc. */
const LOUD = ["too_dark", "label_conflict_near_duplicate", "cross_patient_duplicate", "plus_mapping_unverified"];
export const loudFlags = (flags: string[]) => LOUD.filter((f) => flags.includes(f)).map((f) => FLAGS[f].toLowerCase());

/** Đọc danh sách; đổi bộ lọc hay trang thì giữ danh sách cũ tới khi có danh sách mới. Lỗi thì bỏ danh sách cũ, vì nó không khớp với bộ lọc đang chọn. */
export function useList<T>(path: string) {
  const { data, error, isPlaceholderData } = useQuery<T>({ queryKey: ["list", path], queryFn: ({ signal }) => request<T>(path, { signal }), placeholderData: keepPreviousData });
  return { data: error ? null : (data ?? null), error, old: isPlaceholderData };
}
