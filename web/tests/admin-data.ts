/** Câu trả lời của API cho khu quản trị. Số liệu bịa. */
const P = (name: string, group: string, description: string) => ({ name, group, description });
const PERMISSIONS = [P("CASE_READ", "clinical", "Xem ca"), P("IMAGE_UPLOAD", "clinical", "Tải ảnh lên"), P("REPORT_GENERATE", "clinical", "Tạo báo cáo"), P("ORG_USER_MANAGE", "org_admin", "Quản lý tài khoản"),
  P("JOB_ADMIN", "system", "Hủy job"), P("CROSS_ORG_AGGREGATE", "system", "Thống kê liên đơn vị")];
const user = (id: string, o: object = {}) => ({ id, org_id: "o", display_name: `Tên ${id}`, roles: ["technician"], status: "active", perm_version: 1, totp_enrolled: false, failed_logins: 0, simulated: true, grant: [], deny: [], effective: ["CASE_READ", "IMAGE_UPLOAD"], last_login: null, ...o });
const job = (id: string, o: object = {}) => ({ id, org: "o", user: "bs", task: "predict", status: "succeeded", images: 2, model_version: "m.x:1", progress: 1, error: null, reasons: [], simulated: false, created: 1.7e9, took_s: 5, can: null, ...o });
const day = (d: string, o: object = {}) => ({ day: d, succeeded: 0, failed: 0, cancelled: 0, queued: 0, running: 0, ...o });

export const ADMIN = {
  system: { parts: [{ id: "mongo", state: "ok", ms: 1.2, version: "7", bytes: 5e6 }, { id: "redis", state: "down" }, { id: "queue", state: "off" }, { id: "storage", state: "set", kind: "local" }, { id: "model", state: "limited", name: "m.x:1-sim" }],
    collections: [{ name: "images", docs: 3, bytes: 10, stored: 2e6, indexes: 1e5 }], locks: null, rate_limit: 120, started: 1.7e9, cache_errors: 4 },
  jobs: { names: { bs: "Phạm Quốc Dũng" }, days: 30, total: 4, images: 8, simulated: 1, p50_s: 5, p95_s: 60, by_status: { succeeded: 1, failed: 2, queued: 1 }, places: ["o", "p"], per_day: [day("2026-04-01", { succeeded: 1, failed: 2 }), day("2026-04-02", { queued: 1 })],
    orgs: [{ org: "o", jobs: 4, images: 8, failed: 2, p50_s: 5, p95_s: null }], errors: [{ error: "enqueue_failed", jobs: 1 }],
    recent: [job("j1"), job("j2", { status: "failed", error: "1 ảnh lỗi", reasons: ["timed_out"], can: "retry" }), job("j3", { status: "queued", took_s: null, can: "cancel" }), job("j4", { status: "failed", simulated: true })] },
  data: { version_count: 2, sources: [{ source: "s1", title: "Bộ một", license: null, declared: null, images: 3, by_status: { ingested: 2, excluded: 1 }, last: null }],
    duplicates: [{ sources: ["s1", "s2"], groups: 22, images: 44, conflicts: 4 }, { sources: ["s1"], groups: 3, images: 6, conflicts: null }],
    versions: [{ id: "dv-2", created: 1.7e9, counts: { train: 5 }, commit: null, preprocess: "p", split: "s", external: null, checksum: "a" }, { id: "dv-1", created: 1.6e9, counts: {}, commit: "abc", preprocess: "p", split: "s", external: null, checksum: "a" }],
    sync: [{ collection: "images", watermark: null, run: null, read: null, updated: null }],
    bench: [{ experiment: "E19", scale: "1x", config: "A_khong_pipeline", runs: 5, median_s: 0.6, rss_mb: 300, wrong: 11, last: 1.7e9 }, { experiment: "E19", scale: "1x", config: "B_pipeline", runs: 5, median_s: 3, rss_mb: null, wrong: 0, last: 1.7e9 }] },
  pipeline: { total: 60, steps: 70, bad: 1, first: 1.6e9, copied: 1.7e9, versions: 3, older_versions: 1, runs: [
    { id: "bdv-2", engines: ["local"], started: 1.7e9, ended: 1.7e9 + 600, commits: ["abcdef012", "1234567aa"], vcpu_hours: 1.25, versions: ["dv-2"], steps: [
      { step: "j6", attempt: 1, status: "failed", error: "Py4JJavaError", started: 1.7e9, seconds: 30, table: "local.gold.manifest", rows: null },
      { step: "j6", attempt: 2, status: "succeeded", error: null, started: 1.7e9 + 60, seconds: 90, table: "local.gold.manifest", rows: 8003 },
      { step: "j7", attempt: 1, status: "succeeded", error: null, started: 1.7e9 + 160, seconds: 30, table: "local.dq.results", rows: 13 },
      { step: "j8", attempt: 1, status: "succeeded", error: null, started: 1.7e9 + 200, seconds: 400, table: "local.gold.data_versions", rows: 1 }] },
    { id: "bdv-1", engines: ["local"], started: 1.6e9, ended: 1.6e9 + 40, commits: [], vcpu_hours: 0.001, versions: [], steps: [{ step: "j7", attempt: 1, status: "stopped", error: null, started: 1.6e9, seconds: 40, table: "local.dq.results", rows: 13 }] }] },
  models: { registry_version: 3, active: "m.x:1-sim", names: { a: "Trần Thị Bình" }, models: [
    { _id: "m.x:1-sim", status: "active", simulated: true, onnx_sha256: "a", data_version: "dv", uploaded_by: "a", activated_by: "b", metrics: { auc_ensemble: 0.9, n_eval: 10 } },
    { _id: "net.y:2", status: "candidate", onnx_file: "m.onnx", onnx_sha256: "b", data_version: "dv", uploaded_by: "a", activated_by: null, metrics: { auc_val: 0.92, auc_val_ci95: [0.8, 0.95], n_val: 10 } },
    { _id: "mine.z:3", status: "candidate", onnx_file: "m.onnx", onnx_sha256: "c", data_version: "dv", uploaded_by: "u1", activated_by: null, metrics: {} }] },
  users: { users: [user("ktv"), user("bs", { roles: ["doctor"], grant: ["CROSS_ORG_AGGREGATE"], effective: ["CASE_READ", "REPORT_GENERATE", "CROSS_ORG_AGGREGATE"] }), user("u1", { roles: ["org_admin"], effective: ["ORG_USER_MANAGE"] }), user("cu", { status: "disabled" })],
    orgs: [{ id: "o", name: "Đơn vị O", status: "active", features: ["CASE_READ", "IMAGE_UPLOAD", "ORG_USER_MANAGE", "CROSS_ORG_AGGREGATE"] }],
    roles: [{ id: "technician", permissions: ["CASE_READ", "IMAGE_UPLOAD"], assignable: true }, { id: "doctor", permissions: ["CASE_READ", "REPORT_GENERATE"], assignable: true }, { id: "org_admin", permissions: ["ORG_USER_MANAGE"], assignable: true }, { id: "sys_admin", permissions: ["JOB_ADMIN"], assignable: false }],
    permissions: PERMISSIONS, grantable: ["REPORT_GENERATE"], removable: ["CASE_READ", "IMAGE_UPLOAD", "REPORT_GENERATE"] },
  orgs: { orgs: [{ id: "o", name: "Đơn vị O", status: "active", features: ["CASE_READ", "IMAGE_UPLOAD"], version: 5.5, share_aggregate: true, retention_days: null, simulated: true, users: 4, active_users: 3 }], permissions: PERMISSIONS.filter((p) => p.name !== "JOB_ADMIN") },
  security: { names: { bs: "Phạm Quốc Dũng" }, checks: [{ id: "no_totp", state: "warn", who: ["bs"] }, { id: "mask_mismatch", state: "ok", who: [] }, { id: "unapproved_system_grant", state: "bad", who: ["bs"] }, { id: "org_without_admin", state: "warn", who: ["o"] }], accounts: { total: 4, active: 3, system: 1, simulated: 1 },
    support: [{ org: "o", user: "hotro", permissions: ["CASE_READ"], reason: "Xem lỗi", by: "bs", until: 1.8e9 }] },
  audit: { names: { u1: "Nguyễn Văn An", ktv: "Bùi Thị Lan", b: "Trần Thị Bình" }, rows: [
    { id: "1", at: 1.7e9, org: "o", actor: "u1", action: "user.permission_change", target: "ktv", approved_by: null, reason: null, simulated: false, changes: [{ field: "deny_mask", added: ["CASE_READ"], removed: [] }, { field: "effective_mask", added: [], removed: ["CASE_READ"] }] },
    { id: "2", at: 1.7e9, org: "o", actor: "u1", action: "org.status_change", target: "o", approved_by: "b", reason: "Thử", simulated: true, changes: [{ field: "status", from: "active", to: "locked" }] }], total: 60, simulated: 1, filtered: false, page: 0, page_size: 50, actions: ["org.status_change", "user.permission_change"], orgs: ["o", "p"] },
};

export const ADMIN_API = Object.fromEntries(Object.entries(ADMIN).map(([k, v]) => [`/admin/${k}`, v]));
export const ADMIN_PERMISSIONS = ["SYSTEM_STATS_VIEW", "JOB_ADMIN", "MODEL_MANAGE", "MODEL_ACTIVATE", "ORG_MANAGE", "AUDIT_VIEW_ALL"];
