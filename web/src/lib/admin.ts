import { date, int, moment } from "./format";

export type State = "neutral" | "waiting" | "success" | "warning" | "error";

// ---------- hạ tầng

export type Part = { id: string; state: "ok" | "down" | "off" | "set" | "limited"; ms?: number; version?: string; bytes?: number; keys?: number; kind?: string; waiting?: number; running?: number; dead?: number | null; name?: string };
export type SystemData = {
  parts: Part[]; collections: { name: string; docs: number; bytes: number; stored: number; indexes: number }[];
  locks: { name: string; ttl_s: number }[] | null; rate_limit: number; started: number; cache_errors: number;
};
export const PART_STATES: Record<Part["state"], { kind: State; text: string }> = {
  ok: { kind: "success", text: "Đang chạy" }, down: { kind: "error", text: "Không trả lời" }, off: { kind: "neutral", text: "Chưa bật" },
  set: { kind: "neutral", text: "Đã cấu hình" }, limited: { kind: "warning", text: "Bản giả lập" },
};
export const troubled = (d: SystemData) => d.parts.filter((p) => p.state === "down" || p.state === "limited");

// ---------- job

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type JobRow = {
  id: string; org: string | null; user: string; task: string; status: JobStatus; images: number; model_version: string; progress: number; error: string | null; reasons: string[];
  simulated: boolean; created: number; took_s: number | null; can: "cancel" | "retry" | null;
};
export type JobsData = {
  days: number; total: number; images: number; simulated: number; p50_s: number | null; p95_s: number | null; by_status: Partial<Record<JobStatus, number>>;
  per_day: ({ day: string } & Record<JobStatus, number>)[]; orgs: { org: string | null; jobs: number; images: number; failed: number; p50_s: number | null; p95_s: number | null }[];
  errors: { error: string | null; jobs: number }[]; places: string[]; recent: JobRow[]; names: Names;
};
export const JOB_STATES: Record<JobStatus, { kind: State; text: string; busy?: boolean }> = {
  queued: { kind: "waiting", text: "Đang chờ" }, running: { kind: "waiting", text: "Đang chạy", busy: true }, succeeded: { kind: "success", text: "Xong" },
  failed: { kind: "error", text: "Lỗi" }, cancelled: { kind: "neutral", text: "Đã hủy" },
};
const REASONS: Record<string, string> = {
  timed_out: "quá thời gian", internal_error: "lỗi trong hàm suy luận", enqueue_failed: "không gửi được vào hàng đợi", image_not_available: "ảnh không còn dùng được",
  model_not_servable: "mô hình không chạy được", no_prediction: "ảnh chưa có dự đoán", prediction_mismatch: "tính lại không khớp dự đoán đã lưu",
};
/** Lý do lỗi: mã đã biết đổi thành chữ, còn lại giữ nguyên để tra nhật ký. */
export const reason = (error: string | null, codes: string[] = []) => [...(error && !(codes.length && /ảnh lỗi$/.test(error)) ? [error] : []), ...codes].map((c) => REASONS[c] ?? c).join("; ");

// ---------- tài khoản và đơn vị

export type Permission = { name: string; group: "clinical" | "org_admin" | "system"; description: string };
export type Role = { id: string; permissions: string[]; assignable: boolean };
export type User = {
  id: string; org_id: string | null; display_name: string | null; roles: string[]; status: "active" | "disabled" | "invited"; perm_version: number;
  totp_enrolled: boolean | null; failed_logins: number | null; simulated: boolean | null; grant: string[]; deny: string[]; effective: string[]; last_login: number | null;
};
export type UsersData = { users: User[]; orgs: { id: string; name: string; status: string; features: string[] }[]; roles: Role[]; permissions: Permission[]; grantable: string[]; removable: string[] };
export type Org = { id: string; name: string; status: "active" | "locked"; features: string[]; version: number; share_aggregate: boolean; retention_days: number | null; simulated: boolean; users: number; active_users: number };
export type OrgsData = { orgs: Org[]; permissions: Permission[] };

export const ROLES: Record<string, string> = { doctor: "bác sĩ", technician: "kỹ thuật viên", org_admin: "quản trị đơn vị", sys_admin: "quản trị hệ thống" };
export const roleNames = (roles: string[]) => roles.map((r) => ROLES[r] ?? r).join(", ");
export const GROUPS: Record<Permission["group"], string> = { clinical: "Ca bệnh, ảnh và kết quả", org_admin: "Quản trị đơn vị", system: "Quản trị hệ thống" };
export const USER_STATES: Record<User["status"], { kind: State; text: string }> = { active: { kind: "success", text: "Đang dùng" }, disabled: { kind: "neutral", text: "Đã khóa" }, invited: { kind: "waiting", text: "Chưa kích hoạt" } };

export type Rights = { roles: string[]; grant: string[]; deny: string[] };

/** Cùng công thức với API: ((quyền của các vai trò, thêm phần cấp thêm) trừ phần bị chặn), rồi chỉ giữ tính năng đơn vị đã bật. Chỉ để xem trước; API tính lại. */
export function rightsOf({ roles, grant, deny }: Rights, all: Role[], features: string[] | null) {
  const has = new Set([...grant, ...all.filter((r) => roles.includes(r.id)).flatMap((r) => r.permissions)]);
  return [...has].filter((p) => !deny.includes(p) && (features === null || features.includes(p)));
}

/** Phần được thêm và phần mất đi giữa hai danh sách. */
export const between = (a: string[], b: string[]) => ({ added: b.filter((x) => !a.includes(x)), removed: a.filter((x) => !b.includes(x)) });

// ---------- bảo mật

export type SecurityData = {
  names: Names;
  checks: { id: string; state: "ok" | "warn" | "bad"; who: string[] }[]; accounts: { total: number; active: number; system: number; simulated: number };
  support: { org: string; user: string; permissions: string[]; reason: string; by: string; until: number }[];
};
type Check = { name: string; good: string; bad: string; of: "user" | "org" | "model" | "text" };
export const CHECKS: Record<string, Check> = {
  mask_mismatch: { name: "Quyền đang lưu khớp với vai trò", good: "Tính lại quyền của mọi tài khoản đều ra đúng số đang lưu.", bad: "Quyền đang lưu khác quyền tính lại. Có thể ai đó đã sửa thẳng trong database.", of: "user" },
  system_bits_outside_role: { name: "Quyền hệ thống chỉ ở quản trị hệ thống", good: "Không tài khoản nào khác giữ quyền hệ thống.", bad: "Tài khoản không phải quản trị hệ thống mà đang giữ quyền hệ thống.", of: "user" },
  unapproved_system_grant: { name: "Quyền liên đơn vị có người thứ hai duyệt", good: "Mọi lần cấp đều có người duyệt khác người cấp.", bad: "Có quyền thống kê liên đơn vị nhưng nhật ký không ghi ai duyệt.", of: "user" },
  model_same_person: { name: "Mô hình đang dùng qua hai người", good: "Người kích hoạt khác người tải lên.", bad: "Một người vừa tải lên vừa kích hoạt mô hình đang dùng.", of: "model" },
  few_system_admins: { name: "Đủ hai quản trị hệ thống", good: "Có từ hai người, nên việc cần hai người duyệt vẫn làm được.", bad: "Còn ít hơn hai người, nên không ai duyệt được việc cần hai người.", of: "user" },
  org_without_admin: { name: "Đơn vị nào cũng có quản trị", good: "Mỗi đơn vị đang mở có ít nhất một người quản lý tài khoản.", bad: "Đơn vị đang mở mà không còn ai quản lý tài khoản.", of: "org" },
  no_totp: { name: "Xác thực hai lớp", good: "Mọi bác sĩ và quản trị đã bật.", bad: "Bác sĩ hoặc quản trị chưa bật xác thực hai lớp. Bản chạy trên máy chưa có mật khẩu nên chưa bật được.", of: "user" },
  failed_logins: { name: "Đăng nhập sai nhiều lần", good: "Không tài khoản nào sai từ 5 lần.", bad: "Đã nhập sai từ 5 lần.", of: "user" },
  dev_login: { name: "Đăng nhập giả lập", good: "Đang tắt.", bad: "Đang mở: ai dùng máy này cũng vào được mọi tài khoản mà không cần mật khẩu. Chỉ bật khi chạy thử.", of: "text" },
  no_rate_limit: { name: "Giới hạn số lần gọi", good: "Redis đang đếm số lần gọi của từng người.", bad: "Redis không trả lời nên hiện không ai bị giới hạn số lần gọi.", of: "text" },
};
export const LEVELS = { ok: { kind: "success", text: "Đạt" }, warn: { kind: "warning", text: "Nên xem" }, bad: { kind: "error", text: "Cần sửa" } } as const;

// ---------- nhật ký

export type Change = { field: string; added?: string[]; removed?: string[]; from?: unknown; to?: unknown };
/** Tên người theo mã tài khoản. Hồ sơ không ghi tên thì không có ở đây, khi đó hiện mã. */
export type Names = Record<string, string>;
/** Tên kèm mã, cho chỗ phải biết đúng là ai: nhật ký và các hộp xác nhận. */
export const withId = (names: Names, id: string) => (names[id] ? `${names[id]} (${id})` : id);
/** Tên người. Có người khác trùng tên trong cùng danh sách thì kèm mã. */
export function nameOf<T extends string | null>(names: Names, id: T): T {
  if (id === null || !names[id]) return id;
  return (Object.entries(names).some(([k, v]) => k !== id && v === names[id]) ? withId(names, id) : names[id]) as T;
}

export type AuditRow = { id: string; at: number; org: string | null; actor: string; action: string; target: string; approved_by: string | null; reason: string | null; simulated: boolean; changes: Change[] };
export type AuditData = { rows: AuditRow[]; names: Names; total: number; simulated: number; filtered: boolean; page: number; page_size: number; actions: string[]; orgs: string[] };

const ACTIONS: Record<string, string> = {
  "user.create": "Tạo tài khoản", "user.permission_change": "Đổi quyền", "user.status_change": "Khóa hoặc mở tài khoản", "user.role_change": "Đổi vai trò", "user.grant": "Cấp thêm quyền", "user.deny": "Chặn quyền",
  "user.grant_system": "Cấp quyền liên đơn vị", "user.recompute_feature": "Tính lại quyền theo đơn vị", "org.create": "Tạo đơn vị", "org.feature_mask": "Đổi tính năng đơn vị", "org.status_change": "Khóa hoặc mở đơn vị",
  "support.grant": "Cấp quyền hỗ trợ", "model.upload": "Tải mô hình lên", "model.activate": "Kích hoạt mô hình", "job.cancel": "Hủy job", "job.retry": "Chạy lại job", "stats.cross_org": "Hỏi thống kê chung",
};
export const actionName = (a: string) => ACTIONS[a] ?? a;
const FIELDS: Record<string, string> = {
  effective_mask: "Quyền", grant_mask: "Cấp thêm", deny_mask: "Chặn", feature_mask: "Tính năng", mask: "Quyền", roles: "Vai trò", status: "Trạng thái", active: "Mô hình đang dùng", registry_version: "Lần đổi mô hình",
  uploaded_by: "Người tải lên", onnx_sha256: "Mã băm tệp mô hình", epsilon: "ε", orgs_included: "Đơn vị tham gia", expires_at: "Hết hạn", images: "Số ảnh",
};
export const fieldName = (f: string) => FIELDS[f] ?? f;
const WORDS: Record<string, string> = { ...ROLES, disabled: "đã khóa", locked: "đã khóa", queued: "đang chờ", running: "đang chạy", failed: "lỗi", cancelled: "đã hủy", succeeded: "xong" };
/** Giá trị trước hoặc sau, viết để đọc được. */
export function shown(field: string, v: unknown): string {
  if (v === null || v === undefined) return "không có";
  if (Array.isArray(v)) return v.map((x) => shown(field, x)).join(", ") || "không có";
  if (typeof v === "number") return field === "epsilon" ? v.toLocaleString("vi-VN") : int(v);
  if (typeof v === "string" && /^\d{4}-\d\d-\d\dT/.test(v)) return moment(Date.parse(v) / 1000);
  if (field === "status" && v === "active") return "đang dùng";
  return typeof v === "string" ? (WORDS[v] ?? (field === "onnx_sha256" ? `${v.slice(0, 12)}…` : v)) : JSON.stringify(v);
}

// ---------- mô hình

export type Model = {
  _id: string; status: "candidate" | "active" | "retired"; simulated?: boolean; onnx_file?: string; onnx_sha256: string; data_version: string; uploaded_by: string | null; activated_by: string | null;
  metrics: { auc_val?: number; auc_val_ci95?: [number, number]; n_val?: number; auc_ensemble?: number; n_eval?: number }; created_at?: string;
};
export type ModelsData = { registry_version: number; active: string | null; models: Model[]; names: Names };
export const MODEL_STATES: Record<Model["status"], { kind: State; text: string }> = { active: { kind: "success", text: "Đang dùng" }, candidate: { kind: "waiting", text: "Chờ kích hoạt" }, retired: { kind: "neutral", text: "Đã thay" } };
/** "densenet121.ra_in1k:d057…" thành tên ngắn và phiên bản. */
export const modelParts = (id: string) => { const [name, version = ""] = id.split(":"); return { name: name.split(".")[0], version }; };

// ---------- dữ liệu

export type DataData = {
  version_count: number;
  sources: { source: string; title: string | null; license: string | null; declared: number | null; images: number; by_status: Record<string, number>; last: number | null }[];
  duplicates: { sources: string[]; groups: number; images: number; conflicts: number | null }[];
  versions: { id: string; created: number; counts: Record<string, number>; commit: string | null; preprocess: string | null; split: string | null; external: string | null; checksum: string | null }[];
  sync: { collection: string; watermark: number | null; run: string | null; read: number | null; updated: number | null }[];
  bench: { experiment: string; scale: string; config: string; runs: number; median_s: number; rss_mb: number | null; wrong: number | null; last: number }[];
};
export const since = (epochS: number | null) => (epochS === null ? "chưa có" : date(epochS));
