# Dump dữ liệu mẫu `rop_ops` (MongoDB)

Dữ liệu mẫu cho kho vận hành MongoDB của đề tài (`DE_TAI_HE_THONG_BIGDATA_ROP_AWS.md` §6.4). Dump gộp 5 bộ dữ liệu công khai đã khảo sát (`KHAO_SAT_BO_DU_LIEU_ROP.md`), và bổ sung các collection ca khám, người dùng, đơn vị lấy từ `DE_XUAT_HE_THONG_WEBSITE.md` §7. Ngày tạo: 21/12/2026.

> **Không chứa pixel ảnh.** Đúng nguyên tắc của đề tài, document chỉ giữ metadata và đường dẫn S3 (`s3://rop-lake-demo/...`, bucket giả định). Ảnh thật nằm ở `data/raw/`.

## Nội dung

| Collection | Số document | Nguồn | Ghi chú |
|---|---:|---|---|
| `datasets` | 5 | **Thật** | License, trích dẫn, số tệp / ảnh / bệnh nhân / ca khám thực đếm |
| `images` | 10.958 | **Thật** | `_id` = SHA256 của tệp gốc; 11.141 tệp → 10.958 ảnh khác nhau (bản trùng tuyệt đối gộp vào `also_seen_at`) |
| `cases` | 2.710 | Thật + giả lập | Một ca = một lượt khám của một bệnh nhân. Các trường giả lập liệt kê trong `simulated_fields` |
| `permissions` | 24 | Thiết kế | Sổ đăng ký bit quyền (bit 0–23), sinh từ `seed/permissions.json` |
| `roles` | 4 | Thiết kế | Mask vai trò: `technician 0xB7`, `doctor 0x1FF7`, `org_admin 0xE009`, `sys_admin 0x3F0000` |
| `organizations` | 5 | Giả lập | Mỗi bộ dữ liệu là một "đơn vị demo"; có `feature_mask` (Int64) và `share_aggregate` (đồng ý tham gia thống kê chung; `org_hvdropdb` không đồng ý) |
| `users` | 18 | Giả lập | Tên người ở `display_name` là tên bịa. Có `roles`, `grant_mask`, `deny_mask`, `effective_mask` (Int64), `perm_version`. Email `@demo.invalid`, **không có mật khẩu** (`password_hash: null`) |
| `support_grants` | 1 | Giả lập | Quyền hỗ trợ tạm thời cho quản trị hệ thống |
| `audit_logs` | 36 | Giả lập | Mọi thay đổi quyền, kèm giá trị trước/sau dạng hex |
| `jobs` | 2.695 | Giả lập | Mỗi ca một job suy luận trong 60 ngày gần nhất; khoảng 1% thất bại |
| `predictions` | 10.750 | Giả lập | Xác suất của 4 mô hình + ensemble, Grad-CAM key, `drift_score`, `ood_flag` |
| `models` | 2 | Giả lập | `0.0.9-sim` (retired), `0.1.0-sim` (active) |
| `sync_state` | 5 | — | Watermark `null` (chưa đồng bộ sang lakehouse) |
| `privacy_ledger` | 2 | Giả lập | Ngân sách ε theo người dùng và tháng (đề tài §6.15.3): `epsilon_budget` 2,0; tháng 11 dùng 0,7, tháng 12 dùng 1,0 (lịch sử giả lập, ε của `cases_by_month` khi đó là 0,2; API nay dùng 0,5); mỗi truy vấn ghi mẫu, ε, các đơn vị được tính |
| `image_vectors` | 10.958 | Giả lập | Một vector float32 512 chiều mỗi ảnh (BSON vector, subtype 9) cho tìm ca tương tự (§6.15.4). `backbone_version: sim-random-0`: ngẫu nhiên, ảnh cùng `dup_group` có vector gần nhau; thay bằng embedding thật ở tuần 9 |

Tổng khoảng 58 MB JSON (riêng `image_vectors` 34 MB), nhỏ hơn nhiều so với giới hạn 512 MB của Atlas M0.

## Phần thật

Lấy từ tệp gốc và từ các bảng kê `data/raw/*/_inspect/`.

### Ảnh
- SHA256, kích thước, số byte, định dạng.
- Mắt (Shenzhen, ROP-VL), thiết bị (Ostrava, FARFUM, HVDROPDB).
- Mask phân đoạn HVDROPDB (`annotations`).
- QC: độ sáng, phương sai Laplacian.

### Bệnh nhân
- `patient_key` (theo hệ ID của từng nguồn).
- Giới tính, tuổi thai, cân nặng lúc sinh.
- Ngày khám thật (ROP-VL), ngày sinh thật (FARFUM), PMA thật (Ostrava).

### Nhãn
- `labels.raw` giữ nguyên nhãn gốc.
- `labels.unified` là nhãn thống nhất theo `mapping_version: lm-0.2`. Cách ánh xạ:

| Nguồn | → `rop_binary` / `rop_stage` | Khác |
|---|---|---|
| Ostrava | DG0 physio, DG1 ROP0 → 0; DG2–4 → 1, GĐ 1–3; DG8 AP-ROP → 1, `aggressive_rop` | DG9 *status post ROP* → mọi trường `null` trừ `plus_status` (nguồn không nói đã điều trị hay tự thoái triển); DG10–12 → 0 + `other_pathology`; PF0/2 → `plus_status` normal/plus; **DG13 (Toxoplasma) → loại, chưa gán nhãn** |
| Shenzhen | Normal → 0; Stage1–3 → 1, GĐ 1–3 | laser scars → `treated`, `rop_binary: null` |
| ROP-VL | Normal → 0; Stage 1–5 → 1, GĐ 1–5; A-ROP → 1, `aggressive_rop` | Laser-treated → `treated`, `rop_binary: null` |
| FARFUM-RoP | `null` (nhãn plus không suy ra có/không ROP) | 1/2/3 → `plus_status` normal/pre-plus/plus (**chưa xác nhận**, cờ `plus_mapping_unverified`) |
| HVDROPDB | ROP → 1, Normal → 0 (phần phân loại) | Ảnh chỉ thuộc phần phân đoạn: nhãn `null` |

Đổi ánh xạ thì sửa cả `spark/labels/label_map.yaml` lẫn `tools/build_seed.py`, dựng lại dump rồi chạy `python tools/update_labels.py`: script chỉ đổi nhãn, lý do loại và cờ QC của ảnh trên MongoDB, giữ `split`, `dup_group` và mô hình đã ghi.

### Lỗi dữ liệu đã biết, ghi thành trạng thái và cờ
- **`status: excluded` (138 ảnh):**
  - 114 ảnh mã DG13 (viêm hắc võng mạc do Toxoplasma, 1 bệnh nhân): không phải ROP, giữ ngoài vì cách chia tập đã chốt trước khi tra được nghĩa mã.
  - 24 ảnh trùng tuyệt đối mà mang nhãn mâu thuẫn: Ostrava 19 (bệnh nhân 40/41), Shenzhen 3, HVDROPDB 1, ROP-VL 1.
- **`dup_group`:**
  - Gồm ảnh trùng tuyệt đối và gần trùng.
  - Gồm cả 22 cặp ảnh Shenzhen ↔ ROP-VL (đo bằng tương quan mạch máu).
  - Là số đo lúc khảo sát. Sau khi chạy J4 và `spark/jobs/j4_write_back.py`, `rop_ops` lấy `dup_group` theo J4 (161 ảnh, 79 nhóm): 4 cặp Shenzhen gộp theo dHash bị tách vì tương quan mạch máu chỉ 0,06–0,16.
- **`qc.flags`:**
  - `cross_patient_duplicate`
  - `label_conflict_near_duplicate`
  - `extension_mismatch_png_as_jpg`: 536 tệp Shenzhen là PNG nhưng mang đuôi `.jpg` (532 ảnh sau khi gộp trùng).
  - `has_exif_device_xml`: FARFUM và Ostrava máy D3.
  - `metadata_out_of_range`: FARFUM patient05 và patient11; giá trị sai được đặt `null`.
  - `no_patient_id`: HVDROPDB.

## Phần giả lập

Phần giả lập được đánh dấu bằng `simulated: true` hoặc liệt kê trong `simulated_fields`. Bộ sinh số ngẫu nhiên cố định seed `20261221`, nên chạy lại script ra đúng kết quả cũ.

### Trong `cases`
- **Ngày sinh**, khi nguồn không có.
- **Ngày khám:**
  - Ostrava: ngày sinh giả lập + (PMA − tuổi thai), nên **khoảng cách giữa các lượt khám là thật**.
  - Nguồn khác không có ngày khám: ngày sinh + 3–10 tuần.
- **PMA**, tính từ ngày sinh và ngày khám.

### Trong `predictions`
- Xác suất sinh từ nhãn thật cộng nhiễu.
- Ảnh máy Forus Neo được cho nhiễu và `drift_score` cao hơn, để mô phỏng thiết bị lạ.
- Chỉ số của model `0.1.0-sim` (AUC 0,916, độ nhạy 0,84, độ đặc hiệu 0,83) **tính trên dự đoán giả lập, không phải hiệu năng mô hình thật**.

### Không dùng cho
- Báo cáo kết quả mô hình.
- Bất kỳ kết luận lâm sàng nào.

## Phân quyền nhị phân (bitmask)

Làm theo `DE_XUAT_HE_THONG_WEBSITE.md` §9. Nguồn duy nhất là [permissions.json](permissions.json): bảng bit, vai trò, `ORG_GRANTABLE = 0x1FFF`, các bit cấm cấp qua `grant_mask` (16–22), mask hỗ trợ. Script dựng dump đọc tệp này và **dừng lại nếu mask vai trò tính ra khác bảng §9.3**.

**Công thức:**

```text
effective_mask = ((OR(mask các vai trò) | grant_mask) & ~deny_mask) & organization.feature_mask
```

Với `sys_admin` không thuộc đơn vị nào thì không áp `feature_mask`. Mọi mask lưu dạng **Int64** (`$numberLong`), kèm bản hex (`effective_mask_hex`) để đọc và để đưa vào JWT.

**Người dùng:** mỗi đơn vị có 3 người:

| Người dùng | Vai trò | Mask |
|---|---|---|
| `usr_qt_*` | doctor + org_admin | `0xFFFF` |
| `usr_bs_*` | doctor | `0x1FF7` |
| `usr_ktv_*` | technician | `0xB7` |

Ngoài ra có 2 quản trị hệ thống `usr_sysadmin` và `usr_sysadmin2` (`0x3F0000`).

**Tình huống mẫu.** Mỗi tình huống đều có bản ghi trong `audit_logs` và làm `perm_version` tăng 1.

| Tình huống | Người dùng | Kết quả |
|---|---|---|
| Cấp thêm quyền | `usr_ktv_shenzhen` được `usr_qt_shenzhen` cấp `REPORT_DOWNLOAD` và `COMPARE_VIEW` | `0xB7 \| 0x1400 = 0x14B7` |
| Chặn quyền (deny thắng) | `usr_bs_rop_vl` bị chặn `IMAGE_DOWNLOAD_ORIGINAL` | `0x1FF7 → 0x1FB7` |
| Đơn vị tắt tính năng | `org_hvdropdb` chưa có thỏa thuận tải ảnh gốc: `feature_mask` tắt bit 6 | Mọi người trong đơn vị mất bit 6 (`0xFFFF → 0xFFBF`) |
| Nghỉ việc | `usr_bs2_farfum`: `deny_mask = 0x1FFF`, `status: disabled` | `0x0` |
| Đổi vai trò | `usr_ktv_ostrava` thành technician + doctor | `0x1FF7` |
| Hỗ trợ tạm thời | `org_shenzhen` cấp cho `usr_sysadmin` mask `0x4000A1` (`SUPPORT_CASE_ACCESS` + chỉ đọc ca / ảnh / kết quả), hết hạn sau 7 ngày | TTL index tự xóa khi hết hạn |
| Nguyên tắc hai người | Model do `usr_sysadmin2` tải lên (`MODEL_MANAGE`), `usr_sysadmin` kích hoạt (`MODEL_ACTIVATE`) | |
| Thống kê chung (bit 23) | `usr_sysadmin` bật bit 23 trong `feature_mask` của `org_shenzhen`, rồi cấp `CROSS_ORG_AGGREGATE` cho `usr_bs_shenzhen` (audit `user.grant_system`, `usr_sysadmin2` duyệt). Bit 23 không thuộc `ORG_GRANTABLE` | `0x1FF7 → 0x801FF7` |

**`check_seed.py` tính lại toàn bộ quyền.** Các kiểm tra:
- **Sổ đăng ký bit:** bit liên tục, không dùng bit 63; mask vai trò khớp tài liệu.
- **`effective_mask`:** khớp công thức với từng người.
- **Chống leo thang quyền:**
  - Không cấp bit 16–22 qua `grant_mask`.
  - Không cấp ngoài `0x1FFF` trong đơn vị.
  - Không tự sửa quyền của mình.
  - Người cấp phải có `ORG_USER_MANAGE` trong đơn vị đó và phải giữ chính các bit đem cấp.
  - Đổi `feature_mask` cần `ORG_MANAGE`.
- **`perm_version`:** bằng 1 + số lần thay đổi đã ghi audit.
- **Quyền hỗ trợ:** đúng mask chỉ đọc, do quản trị của chính đơn vị cấp.
- **Nguyên tắc hai người** khi kích hoạt model.
- **Dữ liệu khám:** người tạo ca có `CASE_CREATE`, người chạy job có `RESULT_VIEW`, cả hai trong đúng đơn vị.

Đã thử với bản cố ý vi phạm 5 quy tắc: script bắt đủ cả 5.

**Truy vấn mẫu:**

```javascript
// Ai quản lý được tài khoản trong đơn vị (bit 13)
db.users.find({ org_id: "org_shenzhen", effective_mask: { $bitsAllSet: [13] } }, { email: 1, effective_mask_hex: 1 })
// Ai đang tải được ảnh gốc (bit 6) ở mọi đơn vị
db.users.find({ effective_mask: { $bitsAllSet: [6] }, status: "active" }, { _id: 1, org_id: 1 })
// Lịch sử thay đổi quyền của một người
db.audit_logs.find({ target: "usr_bs_rop_vl" }).sort({ at: 1 })
```

## Nạp vào MongoDB

Cần `mongosh` và [MongoDB Database Tools](https://www.mongodb.com/try/download/database-tools) (`mongoimport`) trong PATH.

```powershell
.\seed\load_seed.ps1
```

```powershell
$env:MONGO_URI = "mongodb+srv://<cluster>/?authSource=%24external&authMechanism=MONGODB-AWS"; .\seed\load_seed.ps1 -Uri $env:MONGO_URI -Drop
```

Với Atlas, đăng nhập bằng IAM role của bạn (không có mật khẩu): chạy `aws login`, rồi đưa credentials vào biến môi trường cho `mongosh`/`mongoimport` bằng `aws configure export-credentials --format powershell | Invoke-Expression`. Role này cần là database user trên Atlas với `dbAdmin` + `readWrite` trên `rop_ops`. Credentials xuất ra chỉ dùng được ít phút: nạp lâu hoặc chạy lại sau thì xuất lại.

Script nạp làm theo thứ tự sau:
1. Chạy `mongo-init.js`: tạo collection kèm `$jsonSchema` validator (`validationLevel: strict`, đọc từ `validators.json`; mask bắt buộc là Int64 ≥ 0) và các index của đề tài §6.4, cùng index cho `support_grants` (TTL theo `expires_at`) và `audit_logs`.
2. Index `jobs.finished_at` dùng **TTL 90 ngày**: job giả lập cũ nhất sẽ bị xóa khoảng 30 ngày sau khi nạp.
3. `mongoimport` từng collection ở chế độ upsert theo `_id`.
4. `-Drop` xóa các collection cũ trước khi nạp.

Không ghi URI có mật khẩu vào tệp.

## Dựng lại và kiểm tra

```powershell
python -I tools/build_seed.py .
```

```powershell
python -I tools/check_seed.py .
```

`check_seed.py` kiểm tra mà không cần MongoDB:
- Parse Extended JSON.
- Áp validator (`bsonType` chuyển sang JSON Schema).
- `_id` không trùng; unique `image_id + model_version` và `org_id + case_code`.
- Mọi tham chiếu chéo đều tồn tại (ảnh → ca, job → ảnh / người dùng / model, dự đoán → ảnh / job).
- `n_images` của ca khớp số ảnh.
- Có đúng một model active; không có dự đoán trên ảnh đã loại.

- Bit 23 chỉ có qua `user.grant_system` của quản trị hệ thống, có người thứ hai duyệt; `privacy_ledger`: người dùng có bit 23, `epsilon_used` = tổng ε các truy vấn và không vượt ngân sách, chỉ tính đơn vị có `share_aggregate`; `image_vectors`: đúng một vector mỗi ảnh, đúng định dạng.

Đã thử với một bản bị làm hỏng có chủ đích: script bắt đủ 6/6 lỗi. `--self-test` cài thêm 3 vi phạm (org_admin cấp bit 23, đơn vị không đồng ý bị tính vào, vượt ngân sách ε) và kiểm tra bắt đủ cả 3.

Trên MongoDB, `check_server.js` còn thử: validator `privacy_ledger` có `$expr epsilon_used <= epsilon_budget` nên mọi ghi vượt ngân sách bị từ chối; trừ ngân sách có điều kiện (còn 1,0 thì yêu cầu 1,5 không khớp, 0,5 khớp); unique `user_id + month`.

## Câu truy vấn mẫu

```javascript
use rop_ops
// Ca có ROP của một đơn vị, mới nhất trước
db.cases.find({ org_id: "org_rop_vl", has_rop: true }).sort({ exam_date: -1 }).limit(5)
// Ảnh bị loại và lý do
db.images.aggregate([{ $match: { status: "excluded" } }, { $group: { _id: { s: "$source", r: "$exclude_reason" }, n: { $sum: 1 } } }])
// Nhóm trùng có ảnh từ nhiều nguồn
db.images.aggregate([{ $match: { dup_group: { $ne: null } } }, { $group: { _id: "$dup_group", src: { $addToSet: "$source" } } }, { $match: { "src.1": { $exists: true } } }])
// Dự đoán ngoài phân bố theo thiết bị
db.predictions.aggregate([{ $match: { ood_flag: true } }, { $lookup: { from: "images", localField: "image_id", foreignField: "_id", as: "i" } }, { $group: { _id: { $first: "$i.device" }, n: { $sum: 1 } } }])
```

Sau khi đã kích hoạt mô hình khác, nạp lại phải dùng `--drop`: dump có sẵn một mô hình `active`, index `one_active` không cho có hai nên script dừng giữa chừng.
