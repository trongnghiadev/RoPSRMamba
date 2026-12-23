// Kiểm tra dump đã nạp trên máy chủ MongoDB thật (bổ sung cho tools/check_seed.py, vốn chạy không cần MongoDB).
// Chạy: mongosh "<URI>" --quiet --eval "var SEED_DIR='<thư mục seed>'" --file check_server.js
const fs = require("fs");
const path = require("path");
const dir = (typeof SEED_DIR !== "undefined") ? SEED_DIR : ".";
const d = db.getSiblingDB("rop_ops");
let fails = 0;
function check(name, ok, detail) {
  print((ok ? "PASS " : "FAIL ") + name + (detail ? "  (" + detail + ")" : ""));
  if (!ok) fails++;
}
function lines(c) {
  return fs.readFileSync(path.join(dir, "rop_ops", c + ".ndjson"), "utf8").split("\n").filter(l => l.trim());
}

// 1. Số document mỗi collection khớp tệp dump
const V = JSON.parse(fs.readFileSync(path.join(dir, "validators.json"), "utf8"));
const names = ["datasets", "permissions", "roles", "organizations", "users", "support_grants", "audit_logs",
               "cases", "images", "models", "jobs", "predictions", "sync_state", "privacy_ledger", "image_vectors"];
names.forEach(c => {
  const want = lines(c).length, got = d.getCollection(c).countDocuments();
  check("đếm " + c, want === got, got + "/" + want);
});

// 2. Validator $jsonSchema đang bật (strict, error)
Object.keys(V).filter(c => !c.startsWith("_")).forEach(c => {
  const info = d.getCollectionInfos({ name: c })[0];
  const o = info && info.options;
  check("validator " + c, !!(o && o.validator && o.validator.$jsonSchema && o.validationLevel === "strict" && o.validationAction === "error"));
});

// 3. Document sai phải bị từ chối
const now = new Date();
const okUser = { _id: "usr_test_invalid", email: "t@demo.invalid", roles: ["doctor"], grant_mask: Long(0), deny_mask: Long(0),
                 effective_mask: Long(0x1FF7), perm_version: 1, status: "active", updated_at: now };
const bad = [
  ["users: thiếu email", "users", (() => { const u = Object.assign({}, okUser); delete u.email; return u; })()],
  ["users: mask kiểu int32 thay vì Int64", "users", Object.assign({}, okUser, { effective_mask: 0x1FF7 })],
  ["users: grant_mask âm", "users", Object.assign({}, okUser, { grant_mask: NumberLong("-1") })],
  ["users: status ngoài danh sách", "users", Object.assign({}, okUser, { status: "root" })],
  ["images: source lạ", "images", { _id: "x".repeat(64), source: "unknown", source_path: "a.jpg", org_id: "org_x", case_id: "c",
                                    width: 1, height: 1, bytes: 1, format: "jpeg", s3: {}, labels: {}, qc: {}, license: "x",
                                    status: "ingested", updated_at: now }],
  ["cases: n_images = 0", "cases", { _id: "case_test_invalid", org_id: "org_x", case_code: "T-0", source: "upload", exam_date: now,
                                     n_images: 0, consent_research_use: false, simulated_fields: [], updated_at: now }],
];
bad.forEach(([name, c, doc]) => {
  let rejected = false;
  try { d.getCollection(c).insertOne(doc); } catch (e) { rejected = e.code === 121; }
  if (!rejected) d.getCollection(c).deleteOne({ _id: doc._id });
  check("từ chối " + name, rejected);
});
// Đối chứng: document hợp lệ phải được nhận (rồi xóa ngay)
let accepted = false;
try { d.users.insertOne(okUser); accepted = true; } catch (e) { print(e.message); }
d.users.deleteOne({ _id: okUser._id });
check("nhận document hợp lệ (đối chứng)", accepted);

// 4. Index quan trọng
function idx(c, key) { return d.getCollection(c).getIndexes().find(i => JSON.stringify(i.key) === JSON.stringify(key)); }
const ttlJobs = idx("jobs", { finished_at: 1 });
check("TTL jobs.finished_at 90 ngày", !!ttlJobs && ttlJobs.expireAfterSeconds === 90 * 24 * 3600);
const ttlGrant = idx("support_grants", { expires_at: 1 });
check("TTL support_grants.expires_at", !!ttlGrant && ttlGrant.expireAfterSeconds === 0);
const uq = idx("predictions", { image_id: 1, model_version: 1 });
check("unique predictions(image_id, model_version)", !!uq && uq.unique === true);
const oneActive = d.models.getIndexes().find(i => i.name === "one_active");
check("models chỉ một active (unique một phần)", !!oneActive && oneActive.unique === true && oneActive.partialFilterExpression.status === "active");

// 5. Truy vấn $bitsAllSet khớp kết quả tính lại từ tệp dump
const users = lines("users").map(l => EJSON.parse(l));
function hasBit(u, b) { return (BigInt(u.effective_mask.toString()) >> BigInt(b)) & 1n; }
const want13 = users.filter(u => u.org_id === "org_shenzhen" && hasBit(u, 13)).map(u => u._id).sort();
const got13 = d.users.find({ org_id: "org_shenzhen", effective_mask: { $bitsAllSet: [13] } }, { _id: 1 }).toArray().map(u => u._id).sort();
check("bit 13 ở org_shenzhen", JSON.stringify(want13) === JSON.stringify(got13), got13.join(","));
const want6 = users.filter(u => u.status === "active" && hasBit(u, 6)).map(u => u._id).sort();
const got6 = d.users.find({ effective_mask: { $bitsAllSet: [6] }, status: "active" }, { _id: 1 }).toArray().map(u => u._id).sort();
check("bit 6 người đang hoạt động", JSON.stringify(want6) === JSON.stringify(got6), got6.length + " người");

// 6. Truy vấn mẫu trong README chạy được
const excl = d.images.countDocuments({ status: "excluded" });
check("ảnh bị loại = 138", excl === 138, String(excl));
const cross = d.images.aggregate([{ $match: { dup_group: { $ne: null } } }, { $group: { _id: "$dup_group", src: { $addToSet: "$source" } } },
                                  { $match: { "src.1": { $exists: true } } }]).toArray().length;
check("có nhóm trùng giữa nhiều nguồn", cross > 0, cross + " nhóm");

// 7. Tính năng mở rộng (§6.15.3, §6.15.4)
const exprOn = (d.getCollectionInfos({ name: "privacy_ledger" })[0].options.validator || {}).$expr;
check("validator privacy_ledger có $expr epsilon_used <= epsilon_budget", !!exprOn);
const pl = d.privacy_ledger.findOne({ month: "2026-12" });
let over = false;
try { d.privacy_ledger.updateOne({ _id: pl._id }, { $inc: { epsilon_used: 5.0 } }); } catch (e) { over = e.code === 121; }
check("từ chối ghi vượt ngân sách ε", over);
// Trừ ngân sách có điều kiện trước khi chạy truy vấn: còn 1,0 thì yêu cầu 1,5 không khớp, yêu cầu 0,5 khớp
const reserve = eps => d.privacy_ledger.updateOne(
  { _id: pl._id, $expr: { $lte: [{ $add: ["$epsilon_used", eps] }, "$epsilon_budget"] } }, { $inc: { epsilon_used: eps } }).modifiedCount;
const r15 = reserve(1.5), r05 = reserve(0.5);
d.privacy_ledger.updateOne({ _id: pl._id }, { $set: { epsilon_used: Double(pl.epsilon_used) } });  // mongosh đọc 1.0 thành số JS 1; ghi lại phải giữ kiểu double
check("trừ ngân sách có điều kiện", r15 === 0 && r05 === 1, "1.5→" + r15 + ", 0.5→" + r05);
let dupMonth = false;
try { d.privacy_ledger.insertOne(Object.assign({}, pl, { _id: "pl_dup", epsilon_used: Double(pl.epsilon_used), epsilon_budget: Double(pl.epsilon_budget) })); d.privacy_ledger.deleteOne({ _id: "pl_dup" }); } catch (e) { dupMonth = e.code === 11000; }
check("unique privacy_ledger(user_id, month)", dupMonth);
let noConsent = false;
try { d.organizations.insertOne({ _id: "org_test", name: "t", status: "active", feature_mask: Long(0), updated_at: now }); d.organizations.deleteOne({ _id: "org_test" }); }
catch (e) { noConsent = e.code === 121; }
check("từ chối đơn vị thiếu share_aggregate", noConsent);
const g23 = d.users.find({ effective_mask: { $bitsAllSet: [23] } }, { _id: 1 }).toArray().map(u => u._id);
check("bit 23 chỉ ở người được cấp", JSON.stringify(g23) === JSON.stringify(["usr_bs_shenzhen"]), g23.join(","));
const badVec = d.image_vectors.countDocuments({ $expr: { $ne: [{ $binarySize: "$vec" }, 2050] } });
check("image_vectors: vector float32 512 chiều", badVec === 0, d.image_vectors.countDocuments() + " vector");

print(fails === 0 ? "\nTất cả kiểm tra đạt." : "\n" + fails + " kiểm tra không đạt.");
if (fails) quit(1);
