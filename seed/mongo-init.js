// Tạo collection, validator ($jsonSchema, strict) và index cho database rop_ops.
// Chạy: mongosh "<URI>" --eval "var SEED_DIR='<đường dẫn thư mục seed>', DROP=false" --file mongo-init.js
const fs = require("fs");
const path = require("path");
const dir = (typeof SEED_DIR !== "undefined") ? SEED_DIR : ".";
const V = JSON.parse(fs.readFileSync(path.join(dir, "validators.json"), "utf8"));
const d = db.getSiblingDB("rop_ops");

const ALL = ["datasets", "permissions", "roles", "organizations", "users", "support_grants", "audit_logs", "cases", "images", "jobs", "predictions", "models", "sync_state", "privacy_ledger", "image_vectors"];
const EXPR = V._expr || {};  // ràng buộc giữa hai trường, thêm cạnh $jsonSchema (ví dụ epsilon_used <= epsilon_budget)
if (typeof DROP !== "undefined" && DROP) {
  // vector_spaces, data_versions: do spark/jobs/vectors_write_back.py và lineage_write_back.py tạo; privacy_releases, uploads: do API ghi; không có trong seed
  ALL.concat(["vector_spaces", "data_versions", "privacy_releases", "uploads"]).forEach(c => { if (d.getCollectionNames().includes(c)) { d.getCollection(c).drop(); print("dropped " + c); } });
}
const existing = d.getCollectionNames();
ALL.forEach(c => {
  const validator = V[c] ? Object.assign({ $jsonSchema: V[c] }, EXPR[c] ? { $expr: EXPR[c] } : {}) : null;
  const opts = validator ? { validator: validator, validationLevel: "strict", validationAction: "error" } : {};
  if (!existing.includes(c)) { d.createCollection(c, opts); print("created " + c); }
  else if (V[c]) { d.runCommand(Object.assign({ collMod: c }, opts)); print("updated validator " + c); }
});

d.datasets.createIndex({ name: 1, version: 1 }, { unique: true });
d.organizations.createIndex({ name: 1 }, { unique: true });
d.users.createIndex({ email: 1 }, { unique: true });
d.users.createIndex({ org_id: 1 });
d.permissions.createIndex({ bit: 1 }, { unique: true });
d.support_grants.createIndex({ user_id: 1, org_id: 1 });
d.support_grants.createIndex({ expires_at: 1 }, { expireAfterSeconds: 0 }); // TTL: tự xóa khi hết hạn
d.audit_logs.createIndex({ org_id: 1, at: -1 });
d.audit_logs.createIndex({ target: 1, at: -1 });
d.audit_logs.createIndex({ at: -1 });
d.cases.createIndex({ org_id: 1, case_code: 1 }, { unique: true });
d.cases.createIndex({ org_id: 1, exam_date: -1 });
d.cases.createIndex({ patient_key: 1, exam_date: 1 });
d.images.createIndex({ source: 1, status: 1 });
d.images.createIndex({ "labels.unified.rop_binary": 1 });
d.images.createIndex({ dup_group: 1 }, { sparse: true });
d.images.createIndex({ case_id: 1 });
d.images.createIndex({ updated_at: 1 });
d.jobs.createIndex({ status: 1, created_at: -1 });
d.jobs.createIndex({ user_id: 1, created_at: -1 });
d.jobs.createIndex({ created_at: -1 });
d.jobs.createIndex({ finished_at: 1 }, { expireAfterSeconds: 90 * 24 * 3600 }); // TTL 90 ngày
d.predictions.createIndex({ image_id: 1, model_version: 1 }, { unique: true });
d.predictions.createIndex({ updated_at: 1 });
d.predictions.createIndex({ case_id: 1 });
d.models.createIndex({ status: 1 }, { name: "one_active", unique: true, partialFilterExpression: { status: "active" } }); // không bao giờ có hai mô hình active
d.privacy_ledger.createIndex({ user_id: 1, month: 1 }, { unique: true });
d.uploads.createIndex({ user_id: 1, created_at: -1 });
d.uploads.createIndex({ created_at: 1 }, { expireAfterSeconds: 30 * 24 * 3600 }); // TTL 30 ngày: chỉ để người tải theo dõi
d.image_vectors.createIndex({ org_id: 1, status: 1 });
d.image_vectors.createIndex({ dup_group: 1 }, { sparse: true });
print("indexes ok");
