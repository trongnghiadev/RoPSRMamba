# ĐỀ XUẤT HỆ THỐNG WEBSITE — BẢN MVP

## RoP-Vessel: dịch vụ web phân đoạn mạch máu võng mạc ở trẻ sinh non (Next.js · Python · R · MongoDB · Redis · Apache Spark · Docker)

**Phiên bản 0.5 — 06/12/2026** (thêm §7.1 lưu trữ dữ liệu ảnh; v0.4: Mongo replica set, Spark tùy chọn, §3.1–3.2) · Trạng thái: đề xuất, chưa triển khai · Loại sản phẩm: MVP cho người dùng thực tế (bác sĩ nhãn khoa nhi, kỹ thuật viên chụp ảnh)

> **Lưu ý quan trọng về tính chất sản phẩm.**
> 1. Mô hình RoP-SR-Mamba **chưa được thực nghiệm và chưa được kiểm chứng lâm sàng** (xem đề cương nghiên cứu V4.1). MVP chỉ được dùng cho người dùng thật trong khuôn khổ **thử nghiệm có kiểm soát**: có đơn vị y tế đối tác, có phê duyệt của hội đồng đạo đức nếu dùng dữ liệu bệnh nhân thật, có đồng ý của người đại diện hợp pháp của trẻ khi cần.
> 2. Kết quả chỉ là **thông tin tham khảo hỗ trợ**, không phải chẩn đoán, không phân loại giai đoạn ROP, không kết luận plus disease, không thay thế khám soi đáy mắt của bác sĩ. Thông điệp này hiển thị trên mọi trang kết quả và báo cáo.
> 3. Phần mềm hỗ trợ chẩn đoán có thể thuộc diện **trang thiết bị y tế** theo quy định Việt Nam (Nghị định 98/2021/NĐ-CP và các văn bản sửa đổi) và dữ liệu sức khỏe là **dữ liệu cá nhân nhạy cảm** theo quy định bảo vệ dữ liệu cá nhân hiện hành. Cần chuyên gia pháp chế xác nhận phân loại và nghĩa vụ trước khi mở cho người dùng ngoài nhóm thử nghiệm. Tài liệu này không phải tư vấn pháp lý.

---

## 1. Bài toán và người dùng

**Vấn đề.** Đánh giá mạch máu võng mạc trên ảnh đáy mắt trẻ sinh non (độ giãn, độ ngoằn ngoèo, mạch nhỏ ở vùng ngoại vi) phụ thuộc kinh nghiệm người đọc và khó định lượng. Một bản đồ mạch máu tự động kèm chỉ số định lượng giúp bác sĩ xem nhanh, so sánh giữa các lần khám và trao đổi giữa các tuyến.

| Nhóm người dùng | Nhu cầu chính | Vai trò hệ thống |
|---|---|---|
| Bác sĩ nhãn khoa nhi | Xem bản đồ mạch, chỉ số, so sánh các lần khám, góp ý chất lượng kết quả | `doctor` |
| Kỹ thuật viên/điều dưỡng chụp ảnh | Tạo ca, tải ảnh, kiểm tra ảnh đạt chất lượng | `technician` |
| Quản trị đơn vị (bệnh viện) | Quản lý tài khoản trong đơn vị, xem thống kê sử dụng | `org_admin` |
| Quản trị hệ thống (nhóm phát triển) | Quản lý phiên bản mô hình, giám sát, hỗ trợ | `sys_admin` |

**Mục tiêu MVP (đo trong giai đoạn thử nghiệm):**

| # | Mục tiêu | Chỉ số |
|---|---|---|
| G1 | Bác sĩ nhận được bản đồ mạch dùng được | ≥70% kết quả được bác sĩ đánh giá "dùng được" trên thang 3 mức (ngưỡng dự kiến) |
| G2 | Nhanh | Thời gian từ tải ảnh đến có kết quả, trung vị < 60 giây/ảnh (đo lại sau khi có GPU thật) |
| G3 | Dễ dùng | Kỹ thuật viên tạo ca và tải ảnh trong < 2 phút không cần hướng dẫn |
| G4 | An toàn dữ liệu | Không sự cố lộ dữ liệu; 100% thao tác có audit log |
| G5 | Thu phản hồi | Mỗi đơn vị thử nghiệm gửi ≥ 1 phản hồi/tuần |

---

## 2. Phạm vi MVP

### 2.1. Có trong MVP

| # | Chức năng | Mô tả |
|---|---|---|
| F1 | Đăng nhập, phân quyền | Tài khoản do quản trị tạo (không tự đăng ký công khai), 4 vai trò thực thi bằng phân quyền nhị phân (bitmask, §9), cấp/chặn từng quyền cho từng người, bắt buộc đổi mật khẩu lần đầu, bật TOTP cho `doctor` và admin |
| F2 | Quản lý ca khám | Ca gắn **mã ca giả danh** do đơn vị tự đặt, tuổi thai lúc sinh và tuổi sau kinh nguyệt (tùy chọn), ngày khám, mắt trái/phải, thiết bị chụp. Không lưu họ tên, ngày sinh, số hồ sơ bệnh án |
| F3 | Tải ảnh | JPG/PNG/TIFF, nhiều ảnh mỗi ca; xóa EXIF; kiểm tra định dạng, kích thước |
| F4 | Kiểm tra chất lượng ảnh | Phát hiện ảnh mờ, quá tối/sáng, thiếu vùng FOV; cảnh báo nhưng vẫn cho phép xử lý |
| F5 | Phân đoạn mạch | Job nền chạy mô hình; hiển thị tiến độ thời gian thực |
| F6 | Xem kết quả | Ảnh gốc, lớp phủ mạch (điều chỉnh độ trong), bản đồ xác suất, bản đồ độ bất định; phóng to/kéo |
| F7 | Chỉ số định lượng | Mật độ mạch trong FOV, tổng chiều dài skeleton, phân bố độ rộng, độ ngoằn ngoèo trung bình các đoạn; **ghi rõ là chỉ số mô tả, không có ngưỡng chẩn đoán** |
| F8 | So sánh hai lần khám | Đặt cạnh nhau hai ảnh cùng mắt ở hai ngày khám, kèm chênh lệch chỉ số (không đăng ký ảnh tự động trong MVP) |
| F9 | Báo cáo PDF | Một trang cho mỗi ca: ảnh, lớp phủ, chỉ số, phiên bản mô hình, tuyên bố miễn trừ; sinh bằng R Quarto |
| F10 | Phản hồi của bác sĩ | Chấm "dùng được / dùng được một phần / không dùng được", đánh dấu vùng sai (vẽ khoanh), ghi chú |
| F11 | Quản trị | Tài khoản, đơn vị, phiên bản mô hình đang chạy, hàng đợi job, thống kê sử dụng |
| F12 | Audit log | Ai xem/tải/xóa ca nào, khi nào |

### 2.2. Chưa có trong MVP (giai đoạn sau)

- Nhận ảnh DICOM, kết nối PACS/HIS.
- Chẩn đoán/phân loại giai đoạn ROP, plus disease (cần nghiên cứu và kiểm chứng riêng).
- Đăng ký ảnh tự động giữa các lần khám, ghép ảnh nhiều vùng.
- Tự đăng ký tài khoản, thanh toán, gói thuê bao.
- Ứng dụng di động.
- Dùng ảnh và phản hồi để huấn luyện lại mô hình tự động (chỉ thu thập có đồng ý; huấn luyện lại làm thủ công, ngoài hệ thống, theo quy trình nghiên cứu).

---

## 3. Vai trò từng công nghệ

| Công nghệ | Vai trò trong MVP | Lý do |
|---|---|---|
| **Next.js** (App Router, TypeScript) | Giao diện bác sĩ/kỹ thuật viên/admin; trình xem ảnh; BFF mỏng giữ phiên đăng nhập trong cookie httpOnly | Một codebase cho UI và lớp API phía giao diện, SSR nhanh |
| **Python – FastAPI** | API nghiệp vụ: ca, ảnh, job, kết quả, phản hồi, phân quyền theo đơn vị | Gần với mã mô hình PyTorch |
| **Python – Inference worker** | Tiền xử lý, kiểm tra chất lượng, chạy mô hình, tính chỉ số mạch | Chạy trên GPU; mô hình Mamba cần CUDA |
| **R – Plumber + Quarto** | Sinh báo cáo PDF mỗi ca; thống kê giám sát chất lượng (tỉ lệ phản hồi "không dùng được" theo đơn vị/thiết bị/phiên bản mô hình, có CI) | Thống kê và báo cáo tái lập |
| **MongoDB** (replica set) | CSDL chính: đơn vị, người dùng, ca, ảnh (metadata), kết quả, phản hồi, audit | Schema linh hoạt cho chỉ số/model card/phản hồi; chạy replica set để có transaction (§3.1) |
| **Redis** | Cache, hàng đợi job, pub/sub tiến độ, rate limit, khóa đăng nhập sai nhiều lần | Độ trễ thấp |
| **DuckDB / Polars** (dịch vụ `analytics`, CPU) | Engine mặc định cho tác vụ lô: tính lại chỉ số, thống kê sử dụng, giám sát drift; đọc/ghi Parquet | Đủ cho hàng chục triệu dòng trên một máy, không cần cụm, R đọc trực tiếp Parquet |
| **Apache Spark** (PySpark, tùy chọn) | Engine thay thế cho cùng các job lô khi vượt ngưỡng ở §3.2; không nằm trên đường xử lý của người dùng | Đường mở rộng ra nhiều máy; mặc định tắt (`--profile spark`) |
| **Docker Compose** | Đóng gói toàn bộ; một máy chủ có GPU | Triển khai đơn giản cho MVP |
| **Nginx** | Cổng vào duy nhất, TLS, giới hạn upload | Ẩn dịch vụ nội bộ |
| **Lưu trữ tệp** | Volume mã hóa trên đĩa máy chủ (MVP); chuyển object storage tương thích S3 (ví dụ MinIO) khi lên nhiều node | Pixel ảnh không đặt trong document Mongo, không dùng GridFS (§7.1) |

> Ghi chú: "Apache Park" trong yêu cầu được hiểu là **Apache Spark**.

### 3.1. Vì sao dùng MongoDB và điều kiện đi kèm

**Lợi ích dùng thật trong hệ thống này:**

| Lợi ích | Dùng ở đâu |
|---|---|
| Schema linh hoạt theo document | `results.metrics` thay đổi theo phiên bản mô hình; `models.card`; `feedback.regions` (GeoJSON); `jobs.params` khác nhau theo loại job. Thêm chỉ số mới không cần migration |
| Document khớp JSON của API | FastAPI/Pydantic ↔ Mongo gần như một-một, ít lớp chuyển đổi |
| TTL index có sẵn | Tự xóa `jobs` cũ, `support_grants` hết hạn mà không cần cron |
| Toán tử bit | `$bitsAllSet` / `$bitsAnySet` tra cứu phân quyền nhị phân (§9) có index |
| Change streams | Đẩy sự kiện khi kết quả mới được ghi (có thể thay một phần pub/sub sau MVP) |
| Mở rộng ngang | Replica set nhiều node, sharding theo `org_id` khi số đơn vị tăng |

**Điểm yếu đã biết và cách bù (bắt buộc trong MVP):**

| Điểm yếu | Biện pháp |
|---|---|
| Transaction nhiều document **chỉ có trên replica set** | Chạy **replica set 1 node** (`rs0`) ngay từ MVP (§12.2); khi có máy thứ hai thì thêm member, không đổi code |
| Không có khóa ngoại, không xóa dây chuyền | Xóa ca, đổi quyền và ghi audit trong **một transaction**; tệp trên đĩa không nằm trong transaction nên dùng mẫu **outbox**: transaction ghi job `delete_files`, worker xóa tệp sau khi commit, thử lại đến khi thành công |
| Không có row-level security | Mọi truy cập đi qua một lớp repository bắt buộc nhận `org_id` và tự thêm vào filter; cấm gọi collection trực tiếp ngoài lớp này (kiểm tra bằng lint); ma trận test chéo đơn vị (§9.7) |
| Schema lỏng dễ sinh dữ liệu bẩn | Bật `$jsonSchema` validator (`validationLevel: strict`) cho `users`, `cases`, `images`, `results`, `audit_logs`; đồng bộ với model Pydantic, CI so khớp hai bên |
| Join khó (`$lookup`) | Phi chuẩn hóa có chủ đích: lặp `org_id`, `case_id` trong `images`, `results`, `feedback`; báo cáo nặng đọc từ Parquet thay vì aggregation phức tạp |
| Ghi audit phải không mất | Ghi với `writeConcern: majority`, `journal: true` |

**Quy mô ước lượng MVP** (giả định khoảng 300 ảnh/ngày): khoảng 110 nghìn ảnh/năm; metadata và chỉ số trong Mongo dưới 1 GB/năm; tệp ảnh và bản đồ kết quả nằm trên volume (hàng trăm GB/năm), không nằm trong Mongo. Một node Mongo dư sức; replica set ở đây là để có transaction và sẵn đường thêm node dự phòng, không phải vì tải.

### 3.2. Vì sao Spark chỉ là tùy chọn và khi nào bật

**Lợi ích Spark mang lại:** xử lý song song trên **nhiều máy** khi dữ liệu vượt RAM/CPU của một máy; đọc/ghi Parquet phân vùng lớn; tích hợp Mongo qua connector.

**Ở quy mô MVP lợi ích này chưa phát sinh:**
- Phần tốn tài nguyên nhất là suy luận trên GPU; Spark không tăng tốc phần này.
- Tính lại chỉ số toàn kho khoảng 110 nghìn ảnh × ~0.5 s ≈ 15 giờ-CPU, chia 8 tiến trình còn khoảng 2 giờ trên một máy.
- Chỉ số theo đoạn khoảng 50 triệu dòng/năm: DuckDB/Polars quét Parquet cỡ này trong vài giây.
- Chi phí khi bật Spark: JVM 2–4 GB RAM mỗi worker, ghim phiên bản Spark/Scala/connector, thêm một hệ thống phải giám sát.

**Thiết kế để chuyển engine không đổi kết quả:**
1. Mọi job lô (`recompute_metrics`, `usage_rollup`, `input_drift`) có **một hợp đồng dữ liệu chung**: đầu vào là danh sách `image_id`/snapshot Mongo xuất ra Parquet, đầu ra là Parquet theo schema cố định trong `datalake/` cộng bản tóm tắt ghi vào Mongo.
2. Phép tính trên từng ảnh nằm trong package `vessel-metrics`, dùng chung cho cả hai engine (DuckDB/Polars gọi qua multiprocessing; Spark gọi qua `mapInPandas`).
3. Biến môi trường `BATCH_ENGINE=duckdb|spark` chọn engine; mặc định `duckdb`.
4. Test **đối chiếu engine**: chạy cùng một tập mẫu bằng hai engine, đầu ra phải trùng (chỉ số số thực trong sai số 1e-6).

**Ngưỡng bật Spark (đo thực tế, bật khi đạt bất kỳ điều kiện nào trong 2 lần đo liên tiếp):**

| Điều kiện | Ngưỡng dự kiến |
|---|---|
| Job lô ban đêm bằng DuckDB/Polars vượt cửa sổ chạy | > 6 giờ |
| Dung lượng `datalake` Parquet | > 1 TB |
| Bảng chỉ số theo đoạn | > 1 tỉ dòng |
| Cần chạy job lô trên nhiều hơn một máy chủ | Có |

Khi bật: thêm máy/worker Spark, đặt `BATCH_ENGINE=spark`, chạy test đối chiếu engine trên dữ liệu thật trước khi chuyển hẳn. Các ngưỡng là giả định lập kế hoạch, điều chỉnh sau khi có số đo.


---

## 4. Kiến trúc

```mermaid
flowchart LR
    U[Bác sĩ / Kỹ thuật viên<br/>trình duyệt] -->|HTTPS| NG[Nginx]
    NG --> NX[Next.js<br/>UI + BFF]
    NX -->|REST| API[FastAPI]
    API --> MG[(MongoDB)]
    API --> RC[(Redis cache)]
    API -->|đẩy job| RQ[(Redis queue)]
    RQ --> IW[Inference worker<br/>GPU]
    RQ --> RS[R Plumber<br/>báo cáo · thống kê]
    IW --> FS[(Volume ảnh &<br/>kết quả, mã hóa)]
    IW --> MG
    RS --> MG
    RS --> FS
    IW -.tiến độ pub/sub.-> RQ
    RQ -.SSE.-> NX
    RQ --> AN[Analytics<br/>DuckDB/Polars]
    AN --> PQ[(Parquet<br/>datalake)]
    AN --> MG
    AN -. BATCH_ENGINE=spark .-> SP[Spark<br/>profile tùy chọn]
    SP --> PQ
```

### 4.1. Nguyên tắc thiết kế

1. **Mọi truy cập dữ liệu đi qua FastAPI**, nơi kiểm tra **bit quyền** (§9) và **phạm vi đơn vị** (người dùng đơn vị A không bao giờ thấy ca của đơn vị B). Mọi truy vấn Mongo bắt buộc có điều kiện `org_id`.
2. **Ảnh không bao giờ phục vụ qua URL công khai.** Next.js lấy ảnh qua API bằng URL ký có hạn (ví dụ 5 phút), header `Cache-Control: private, no-store`.
3. **Suy luận luôn bất đồng bộ.** Tải ảnh xong → tạo job → trả ngay; giao diện nhận tiến độ qua SSE.
4. **Mỗi kết quả gắn phiên bản**: `model_version`, `model_sha256`, `preprocess_version`, `code_commit`. Kết quả cũ không bị ghi đè khi đổi mô hình; bản mới được thêm và đánh dấu bản hiện hành.
5. **Lỗi mô hình không được im lặng.** Nếu ảnh không đạt chất lượng hoặc mô hình lỗi, kết quả hiển thị rõ trạng thái và lý do, không hiện bản đồ trống như kết quả hợp lệ.

---

## 5. Luồng sử dụng chính

### 5.1. Tạo ca và nhận kết quả

```mermaid
sequenceDiagram
    participant K as Kỹ thuật viên
    participant N as Next.js
    participant A as FastAPI
    participant Q as Redis queue
    participant W as Inference worker
    participant R as R service
    participant D as Bác sĩ
    K->>N: Tạo ca (mã giả danh, mắt, thiết bị) + tải ảnh
    N->>A: POST /cases, POST /cases/{id}/images
    A->>A: Kiểm tra quyền, xóa EXIF, SHA256, lưu volume
    A->>Q: job inference(image_id)
    A-->>N: 202 + job_id
    W->>Q: lấy job
    W->>W: QC ảnh → tiền xử lý → mô hình → chỉ số
    W-->>N: tiến độ (pub/sub → SSE)
    W->>A: lưu kết quả, đặt trạng thái
    A->>Q: job report(case_id)
    R->>Q: lấy job, sinh PDF
    D->>N: Mở ca, xem lớp phủ, chỉ số, tải PDF
    D->>N: Gửi phản hồi chất lượng
```

### 5.2. Trạng thái một ảnh

`uploaded` → `qc_running` → (`qc_warning` | `qc_ok`) → `inferring` → `succeeded` | `failed`

Mỗi chuyển trạng thái ghi thời điểm; job thất bại tự thử lại tối đa 2 lần với lỗi tạm thời (hết bộ nhớ GPU, mất kết nối), không thử lại với lỗi dữ liệu.

### 5.3. Đổi phiên bản mô hình

1. `sys_admin` tải checkpoint mới kèm **model card** (dữ liệu huấn luyện, kết quả kiểm chứng ngoài, giới hạn đã biết).
2. Chạy **shadow mode** trên một tập ảnh đã có kết quả (job lô qua dịch vụ `analytics`; engine DuckDB/Polars hoặc Spark theo §3.2), so sánh chỉ số và lớp phủ với bản đang chạy; R sinh báo cáo so sánh.
3. Chỉ kích hoạt khi admin duyệt; người dùng thấy ghi chú "kết quả từ phiên bản X".
4. Luôn giữ khả năng quay lại phiên bản trước (rollback) bằng một thao tác.

---

## 6. Mô hình và suy luận

| Hạng mục | Đề xuất MVP |
|---|---|
| Mô hình chạy | Phiên bản đầu dùng **mô hình baseline đã kiểm chứng tốt nhất của nhóm** (ví dụ U-Net huấn luyện theo đề cương), gắn nhãn rõ. Chỉ thay bằng RoP-SR-Mamba khi mô hình đã qua kiểm chứng ngoài (cổng M6 trong đề cương) |
| Phần cứng | Máy chủ có GPU NVIDIA (CUDA). Kernel `mamba-ssm` cần CUDA; backend PyTorch thuần chạy CPU được nhưng chậm, chỉ dùng dự phòng |
| Đóng gói mô hình | Checkpoint + `model_card.md` + `preprocess.json` + SHA256; lưu ở volume `models` chỉ đọc |
| Tiền xử lý | Đúng recipe lúc huấn luyện (resize giữ tỷ lệ, padding, chuẩn hóa); phiên bản hóa |
| Đầu ra | Bản đồ xác suất (PNG 16-bit hoặc NPY nén), mask nhị phân theo ngưỡng đã khóa, bản đồ độ bất định, skeleton |
| Chỉ số mạch | Tính bằng package dùng chung `vessel-metrics` (Python), cùng mã cho worker, dịch vụ `analytics` và Spark |
| Giới hạn hiển thị | Cảnh báo khi ảnh khác xa phân bố huấn luyện (thiết bị lạ, độ phân giải lạ, QC kém): "độ tin cậy thấp" |

---

## 7. Mô hình dữ liệu MongoDB

| Collection | Trường chính | Index |
|---|---|---|
| `organizations` | `name`, `status`, `feature_mask` (Int64), `pilot_agreement_ref`, `ethics_approval_ref`, `data_retention_days` | `name` unique |
| `users` | `org_id`, `email`, `password_hash` (argon2id), `roles`, `grant_mask`, `deny_mask`, `effective_mask` (Int64), `perm_version`, `totp_secret_enc`, `failed_logins`, `status` | `email` unique, `org_id` |
| `support_grants` | `org_id`, `user_id`, `mask`, `reason`, `granted_by`, `expires_at` | `user_id+org_id`, TTL theo `expires_at` |
| `cases` | `org_id`, `case_code` (giả danh), `ga_weeks`, `pma_weeks`, `exam_date`, `created_by`, `consent_research_use` (bool) | `org_id+case_code`, `org_id+exam_date` |
| `images` | `org_id`, `case_id`, `eye` (OD/OS), `device`, `captured_at`, `original` {backend, key, mime, bytes, sha256, width, height, channels, bit_depth, metadata_stripped}, `variants` {thumb, preview}, `qc` {score, flags, fov_ratio}, `status`, `current_result_id` (chi tiết §7.1) | `org_id+case_id`, `org_id+status`, `org_id+original.sha256` |
| `results` | `org_id`, `image_id`, `model` {version, sha256, preprocess_version, code_commit}, `threshold`, `files` {mask, prob, uncert: key, format, sha256}, `metrics` {density, length_px, width_hist, tortuosity_mean}, `segments` {count, parquet_partition}, `ood_flag`, `is_current` (chi tiết §7.1) | `image_id+is_current`, `model.version` |
| `reports` | `org_id`, `case_id`, `result_ids`, `pdf_key`, `generated_at`, `r_session_hash` | `case_id` |
| `feedback` | `org_id`, `result_id`, `user_id`, `rating`, `regions` (GeoJSON đa giác theo tọa độ ảnh), `note` | `result_id`, `org_id+created_at` |
| `models` | `version`, `sha256`, `arch`, `card`, `status` (shadow/active/retired), `activated_by`, `activated_at` | `version` unique |
| `jobs` | `type`, `org_id`, `status`, `progress`, `attempts`, `error`, `params`, `timestamps` | `status+created_at`, TTL cho job đã xong > 30 ngày |
| `audit_logs` | `org_id`, `actor_id`, `action`, `target`, `ip`, `at` | `org_id+at`; không xóa trong thời hạn lưu theo hợp đồng |

**Lưu tệp:** pixel ảnh và bản đồ kết quả **không** nằm trong document Mongo; tệp nằm ở kho tệp (volume mã hóa ở MVP, object storage tương thích S3 khi mở rộng), Mongo giữ metadata, khóa tệp và SHA256. Chi tiết ở §7.1.

**Xóa dữ liệu:** khi đơn vị yêu cầu xóa một ca, **một transaction** xóa `cases`, `images`, `results`, `reports`, `feedback` liên quan, ghi `audit_logs` và tạo job `delete_files` (mẫu outbox, §3.1); worker xóa tệp sau khi commit. Audit log giữ lại ghi nhận việc xóa (không chứa ảnh). Hết `data_retention_days` thì job định kỳ xóa tự động theo cùng quy trình. Parquet trong `datalake` chỉ chứa `image_id` giả danh và chỉ số; job xóa cũng ghi danh sách `image_id` bị xóa để lần tổng hợp kế tiếp loại bỏ.

**Transaction bắt buộc dùng cho:** xóa ca; thay đổi `roles`/`grant_mask`/`deny_mask` kèm tăng `perm_version` và audit; kích hoạt/rollback mô hình (đổi `is_current` hàng loạt kèm audit).

**Validator:** `$jsonSchema` với `validationLevel: "strict"`, `validationAction: "error"` cho các collection chính; tạo trong `scripts/mongo-init.js`.

### 7.1. Lưu trữ dữ liệu ảnh

**Nguyên tắc:** không lưu pixel ảnh trong document Mongo. Tệp nằm ở kho tệp; Mongo giữ metadata, khóa tệp (`key`) và SHA256. Dữ liệu nhỏ có cấu trúc (chỉ số tóm tắt, vùng khoanh phản hồi) mới nằm trực tiếp trong document.

#### 7.1.1. So sánh phương án

| Phương án | Ưu | Nhược | Quyết định |
|---|---|---|---|
| Nhúng BinData trong document | Đơn giản | Giới hạn 16 MB/document; document phình to làm chậm truy vấn, cache, index, replication | Không dùng |
| GridFS (chunk 255 KB) | Một hệ thống, một bản sao lưu; replica set tự sao chép | CSDL phình hàng trăm GB/năm; sao lưu, khôi phục chậm; phục vụ ảnh tốn tài nguyên Mongo | Không dùng trong MVP |
| **Kho tệp ngoài + metadata trong Mongo** | Mongo gọn (dưới khoảng 1 GB/năm metadata); URL ký có hạn; chuyển S3 dễ | Phải giữ nhất quán hai hệ thống | **Chọn**; nhất quán bằng quy tắc §7.1.4 |

#### 7.1.2. Định dạng từng loại tệp

| Loại | Định dạng | Lý do |
|---|---|---|
| Ảnh gốc | Giữ đúng bytes đã tải lên (JPG/PNG/TIFF); xóa metadata EXIF/XMP/tEXt **không mã hóa lại** | Mã hóa lại JPEG làm giảm chất lượng và đổi đầu vào mô hình |
| Ảnh đã tiền xử lý (tùy chọn) | PNG 8-bit theo `preprocess_version` | Tái lập đầu vào mô hình; có thể không lưu mà sinh lại |
| Mask nhị phân | PNG 1-bit hoặc 8-bit (0/255) | Không mất dữ liệu, rất nhỏ; **không dùng JPEG** vì làm nhòe biên mạch |
| Bản đồ xác suất | PNG 8-bit (xác suất × 255); PNG 16-bit nếu cần chính xác hơn | Mức 1/255 đủ cho hiển thị và đổi ngưỡng |
| Bản đồ độ bất định | PNG 8-bit | Như trên |
| Skeleton / chỉ số theo đoạn | Parquet trong `datalake` (một dòng mỗi đoạn); Mongo chỉ giữ tóm tắt | Khoảng 500 đoạn/ảnh, nhúng vào document sẽ phình to |
| Thumbnail / preview | WebP (hoặc JPEG) 256 px / 1024 px | Hiển thị nhanh; được phép nén mất dữ liệu |
| Lớp phủ màu | Không lưu; trình duyệt ghép mask lên preview, chỉnh độ trong | Tiết kiệm dung lượng, đổi màu tức thì |

**Bố cục khóa tệp** (theo ID, không chứa mã ca):

```text
org/{org_id}/img/{image_id}/original.{jpg|png|tif}
org/{org_id}/img/{image_id}/thumb.webp
org/{org_id}/img/{image_id}/preview.webp
org/{org_id}/res/{result_id}/mask.png
org/{org_id}/res/{result_id}/prob.png
org/{org_id}/res/{result_id}/uncert.png
datalake/segments/model_version={v}/org_id={o}/part-*.parquet
```

#### 7.1.3. Mẫu document

**`images`**

```json
{
  "_id": "ObjectId",
  "org_id": "ObjectId",
  "case_id": "ObjectId",
  "eye": "OD",
  "device": "RetCam",
  "captured_at": "ISODate",
  "original": {
    "backend": "fs",
    "key": "org/{org_id}/img/{image_id}/original.jpg",
    "mime": "image/jpeg",
    "bytes": 412345,
    "sha256": "hex",
    "width": 1600,
    "height": 1200,
    "channels": 3,
    "bit_depth": 8,
    "metadata_stripped": true
  },
  "variants": {
    "thumb":   { "key": "org/{org_id}/img/{image_id}/thumb.webp",   "width": 256,  "sha256": "hex" },
    "preview": { "key": "org/{org_id}/img/{image_id}/preview.webp", "width": 1024, "sha256": "hex" }
  },
  "qc": { "score": 0.82, "flags": ["low_contrast"], "fov_ratio": 0.91 },
  "status": "succeeded",
  "current_result_id": "ObjectId",
  "created_by": "ObjectId",
  "created_at": "ISODate"
}
```

**`results`** (mỗi lần chạy mô hình là một document mới, không ghi đè)

```json
{
  "_id": "ObjectId",
  "org_id": "ObjectId",
  "image_id": "ObjectId",
  "model": { "version": "baseline-unet-1.2", "sha256": "hex", "preprocess_version": "p3", "code_commit": "abc123" },
  "threshold": 0.5,
  "files": {
    "mask":   { "key": "org/{org_id}/res/{result_id}/mask.png",   "format": "png-1bit", "sha256": "hex" },
    "prob":   { "key": "org/{org_id}/res/{result_id}/prob.png",   "format": "png-8bit", "scale": 255, "sha256": "hex" },
    "uncert": { "key": "org/{org_id}/res/{result_id}/uncert.png", "format": "png-8bit", "sha256": "hex" }
  },
  "metrics": { "density": 0.081, "length_px": 15234, "width_hist": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "tortuosity_mean": 1.12 },
  "segments": { "count": 487, "parquet_partition": "model_version=baseline-unet-1.2/org_id={org_id}" },
  "ood_flag": false,
  "is_current": true,
  "created_at": "ISODate"
}
```

Các giá trị số ở trên chỉ minh họa cấu trúc. `feedback.regions` lưu đa giác theo **tọa độ pixel của ảnh gốc** (`[[x, y], ...]`) kèm `width`/`height` để quy đổi; không dùng index `2dsphere` vì đó là tọa độ địa lý.

#### 7.1.4. Nhất quán giữa Mongo và kho tệp

1. **Ghi tệp trước, document sau:** tải vào thư mục tạm → tính SHA256 → chuyển sang khóa chính thức → insert document. Insert lỗi thì job dọn dẹp xóa tệp mồ côi trong thư mục tạm sau 24 giờ.
2. **Xóa:** document xóa trong transaction, tệp xóa qua outbox (§3.1).
3. **Đổi ảnh hiển thị:** `current_result_id` và `results.is_current` đổi trong cùng một transaction.
4. **Đối soát hằng tuần** (dịch vụ `analytics`): liệt kê tệp không có document và document không có tệp; kiểm tra lại SHA256 của khoảng 1% tệp chọn ngẫu nhiên; ghi báo cáo và cảnh báo nếu lệch.
5. **Trùng ảnh:** index `org_id + original.sha256` phát hiện tải trùng trong cùng đơn vị; hỏi người dùng gắn vào ca hiện có hay vẫn tạo bản mới.
6. **Phục vụ ảnh:** chỉ qua URL ký có hạn (§4.1), `Cache-Control: private, no-store`; tệp đọc từ kho, không đi qua Mongo.
7. **Giới hạn của việc xóa metadata:** không xóa được chữ in trên ảnh (tên bệnh nhân do máy chụp in lên); giữ bước cảnh báo và yêu cầu cắt bỏ trước khi tải (§13).

**Ước lượng dung lượng** (giả định 300 ảnh/ngày, ảnh gốc khoảng 0.5–2 MB, mask/prob/uncert/preview tổng khoảng 1–2 MB): khoảng 0.45–1.2 GB/ngày, tức khoảng 165–440 GB/năm trên kho tệp; Mongo chỉ tăng vài trăm MB/năm. Đo lại khi có ảnh thật.

---

## 8. API chính (FastAPI, tiền tố `/api/v1`)

| Phương thức | Đường dẫn | Bit quyền yêu cầu (§9) | Mô tả |
|---|---|---|---|
| `POST` | `/auth/login`, `/auth/totp/verify`, `/auth/refresh`, `/auth/logout` | công khai / đã đăng nhập | Đăng nhập 2 bước |
| `GET` | `/cases` | `CASE_READ` | Danh sách ca trong đơn vị |
| `POST` | `/cases` | `CASE_CREATE` | Tạo ca |
| `GET` · `PATCH` · `DELETE` | `/cases/{id}` | `CASE_READ` · `CASE_UPDATE` · `CASE_DELETE` | Chi tiết, sửa, xóa |
| `POST` | `/cases/{id}/images` | `IMAGE_UPLOAD` | Tải ảnh (multipart, ≤ 25 MB/ảnh, dự kiến) |
| `GET` | `/images/{id}/file?variant=thumb\|preview\|mask\|prob\|uncert` | `IMAGE_VIEW` | URL ký có hạn để xem (lớp phủ do trình duyệt ghép, §7.1.2) |
| `GET` | `/images/{id}/file?variant=original&download=1` | `IMAGE_VIEW \| IMAGE_DOWNLOAD_ORIGINAL` | Tải ảnh gốc |
| `GET` | `/images/{id}/result` | `RESULT_VIEW` | Kết quả hiện hành và chỉ số |
| `POST` | `/images/{id}/rerun` | `RESULT_RERUN` | Chạy lại với mô hình hiện hành |
| `GET` | `/cases/{id}/compare?a={image}&b={image}` | `RESULT_VIEW \| COMPARE_VIEW` | So sánh hai lần khám |
| `POST` · `GET` | `/cases/{id}/report` | `REPORT_GENERATE` · `REPORT_DOWNLOAD` | Tạo, tải báo cáo PDF |
| `POST` | `/results/{id}/feedback` | `FEEDBACK_SUBMIT` | Gửi phản hồi |
| `GET` | `/jobs/{id}` · SSE `/jobs/{id}/events` | người tạo job, hoặc `JOB_ADMIN` | Trạng thái, tiến độ |
| `GET` · `POST` · `PATCH` | `/admin/users` | `ORG_USER_MANAGE` (trong đơn vị) | Tạo tài khoản, gán vai trò, grant/deny |
| `GET` · `POST` | `/admin/orgs` | `ORG_MANAGE` | Quản lý đơn vị, `feature_mask` |
| `GET` · `POST` | `/admin/models` | `MODEL_MANAGE` | Tải phiên bản mô hình, chạy shadow |
| `POST` | `/admin/models/{v}/activate` | `MODEL_ACTIVATE` | Kích hoạt, rollback (người duyệt khác người tải lên) |
| `GET` | `/admin/stats` | `ORG_STATS_VIEW` (đơn vị) hoặc `SYSTEM_STATS_VIEW` (toàn hệ thống) | Thống kê sử dụng, tỉ lệ phản hồi |
| `GET` | `/admin/audit` | `AUDIT_VIEW_ORG` hoặc `AUDIT_VIEW_ALL` | Xem audit log |
| `POST` | `/admin/support-access` | `ORG_USER_MANAGE` của đơn vị cấp quyền | Cấp quyền hỗ trợ tạm thời `SUPPORT_CASE_ACCESS` |
| `GET` | `/me/permissions` | đã đăng nhập | Trả `perm_mask` (chuỗi hex) và `perm_version` cho giao diện |
| `GET` | `/health`, `/ready` | nội bộ | Healthcheck |

Dịch vụ R (nội bộ): `POST /reports/case`, `POST /stats/feedback-monitor`, `POST /stats/model-compare`, `GET /health`.

---

## 9. Phân quyền nhị phân (bitmask)

### 9.1. Ý tưởng

Mỗi quyền nguyên tử là **một bit** trong một số nguyên 64-bit. Vai trò là một **mặt nạ (mask)** gồm nhiều bit. Quyền hiệu lực của một người dùng là phép OR các mask vai trò, cộng quyền cấp thêm, trừ quyền bị chặn, rồi giới hạn bởi tính năng mà đơn vị được bật. Kiểm tra quyền chỉ là một phép AND:

```text
có_quyền(user, required) ⇔ (user.perm_mask & required) == required
```

Ưu điểm: kiểm tra rất nhanh (O(1)), lưu gọn một số trong JWT và Redis, kết hợp nhiều quyền trong một biểu thức, dễ truy vấn trong MongoDB bằng `$bitsAllSet`. Vai trò (mục 1) vẫn giữ để người quản trị dễ hiểu; bitmask là lớp thực thi bên dưới.

### 9.2. Bảng bit quyền (sổ đăng ký, chỉ thêm, không tái sử dụng bit)

| Bit | Hằng số | Giá trị hex | Ý nghĩa |
|---:|---|---|---|
| 0 | `CASE_READ` | `0x1` | Xem danh sách và chi tiết ca trong đơn vị |
| 1 | `CASE_CREATE` | `0x2` | Tạo ca |
| 2 | `CASE_UPDATE` | `0x4` | Sửa thông tin ca |
| 3 | `CASE_DELETE` | `0x8` | Xóa ca (kèm tệp) |
| 4 | `IMAGE_UPLOAD` | `0x10` | Tải ảnh lên |
| 5 | `IMAGE_VIEW` | `0x20` | Xem ảnh, lớp phủ trong trình xem |
| 6 | `IMAGE_DOWNLOAD_ORIGINAL` | `0x40` | Tải ảnh gốc về máy |
| 7 | `RESULT_VIEW` | `0x80` | Xem kết quả và chỉ số |
| 8 | `RESULT_RERUN` | `0x100` | Chạy lại phân đoạn |
| 9 | `REPORT_GENERATE` | `0x200` | Tạo báo cáo PDF |
| 10 | `REPORT_DOWNLOAD` | `0x400` | Tải báo cáo PDF |
| 11 | `FEEDBACK_SUBMIT` | `0x800` | Gửi phản hồi chất lượng |
| 12 | `COMPARE_VIEW` | `0x1000` | So sánh hai lần khám |
| 13 | `ORG_USER_MANAGE` | `0x2000` | Quản lý tài khoản trong đơn vị |
| 14 | `ORG_STATS_VIEW` | `0x4000` | Thống kê của đơn vị |
| 15 | `AUDIT_VIEW_ORG` | `0x8000` | Xem audit log của đơn vị |
| 16 | `MODEL_MANAGE` | `0x10000` | Tải mô hình, chạy shadow |
| 17 | `MODEL_ACTIVATE` | `0x20000` | Kích hoạt, rollback mô hình |
| 18 | `SYSTEM_STATS_VIEW` | `0x40000` | Thống kê toàn hệ thống (không chứa dữ liệu ca) |
| 19 | `ORG_MANAGE` | `0x80000` | Tạo/khóa đơn vị, đặt `feature_mask` |
| 20 | `JOB_ADMIN` | `0x100000` | Xem, hủy, thử lại job của mọi người |
| 21 | `AUDIT_VIEW_ALL` | `0x200000` | Xem audit log toàn hệ thống |
| 22 | `SUPPORT_CASE_ACCESS` | `0x400000` | Truy cập ca của một đơn vị để hỗ trợ; chỉ cấp tạm thời |
| 23–62 | *(dự trữ)* | | Thêm quyền mới ở cuối |
| 63 | *(không dùng)* | | Bit dấu của Int64, tránh lỗi số âm |

Nhóm bit: **0–12 lâm sàng**, **13–15 quản trị đơn vị**, **16–22 quản trị hệ thống**.

### 9.3. Mask theo vai trò

| Vai trò | Bit | Mask |
|---|---|---|
| `technician` | 0, 1, 2, 4, 5, 7 | `0xB7` |
| `doctor` | 0–12 trừ 3 (không xóa ca) | `0x1FF7` |
| `org_admin` | 0, 3, 13, 14, 15 | `0xE009` |
| `sys_admin` | 16–21 | `0x3F0000` |

- Một người có thể giữ nhiều vai trò; ví dụ bác sĩ kiêm quản trị đơn vị: `0x1FF7 | 0xE009 = 0xFFFF`.
- `sys_admin` **mặc định không có quyền xem ca bệnh** (không có bit 0–12). Khi cần hỗ trợ, đơn vị cấp `SUPPORT_CASE_ACCESS` có thời hạn (ví dụ 24 giờ), có lý do, được ghi audit; bit này chỉ cho đọc (`CASE_READ | IMAGE_VIEW | RESULT_VIEW`) trong đúng đơn vị đó.
- Tách `MODEL_MANAGE` và `MODEL_ACTIVATE`: API từ chối kích hoạt nếu người kích hoạt cũng là người tải mô hình lên (nguyên tắc hai người).

### 9.4. Tính quyền hiệu lực

```text
role_mask      = OR(ROLE_MASK[r] for r in user.roles)
effective_mask = ((role_mask | user.grant_mask) & ~user.deny_mask) & org.feature_mask
```

| Thành phần | Ý nghĩa | Ai được sửa |
|---|---|---|
| `roles` | Danh sách vai trò | `ORG_USER_MANAGE` (chỉ vai trò `technician`, `doctor`, `org_admin`); `ORG_MANAGE` cho mọi vai trò |
| `grant_mask` | Cấp thêm từng bit cho một người | `org_admin` chỉ được cấp trong `ORG_GRANTABLE = 0x1FFF` (bit lâm sàng) |
| `deny_mask` | Chặn từng bit, **luôn thắng** grant | `org_admin`, `sys_admin` |
| `org.feature_mask` | Tính năng đơn vị được bật (ví dụ đơn vị chưa ký thỏa thuận tải ảnh gốc thì tắt bit 6) | `ORG_MANAGE` |

**Chống leo thang quyền:**
1. Người gán quyền không thể cấp bit mà chính họ không có: `new_grant & ~actor.effective_mask == 0`.
2. `org_admin` không được tự sửa quyền của mình.
3. Bit 16–22 chỉ được cấp qua vai trò `sys_admin` hoặc luồng hỗ trợ tạm thời, không qua `grant_mask`.
4. Mọi thay đổi `roles`, `grant_mask`, `deny_mask`, `feature_mask` ghi audit với giá trị trước/sau (hex) và tăng `perm_version`.

**Phạm vi dữ liệu vẫn tách khỏi bit.** Bit trả lời câu hỏi "được làm gì"; `org_id` trả lời "trên dữ liệu của ai". API luôn kiểm tra cả hai: có bit **và** tài nguyên thuộc `org_id` của người dùng (hoặc có hỗ trợ tạm thời còn hạn cho đơn vị đó).

### 9.5. Lưu trữ và đồng bộ

- MongoDB `users`: `roles`, `grant_mask` (Int64), `deny_mask` (Int64), `effective_mask` (Int64, tính sẵn để tra cứu), `perm_version` (int). `organizations`: `feature_mask` (Int64). `support_grants`: `org_id`, `user_id`, `mask`, `reason`, `expires_at` (TTL index tự xóa khi hết hạn).
- Tìm người có quyền quản lý tài khoản trong đơn vị: `db.users.find({org_id, effective_mask: {$bitsAllSet: [13]}})`.
- **Sổ đăng ký bit một nguồn duy nhất:** `packages/permissions/permissions.json`; script sinh hằng số cho Python (`IntFlag`) và TypeScript (`BigInt`). CI kiểm tra không có bit bị đổi nghĩa hay xóa so với nhánh chính.
- **JWT** chứa `pm` (mask dạng **chuỗi hex**) và `pv` (`perm_version`). Không dùng kiểu number của JavaScript cho mask: phép bitwise của JS chỉ 32-bit và số chỉ chính xác đến 2^53.
- **Thu hồi ngay:** Redis giữ `perm:{user_id} = {mask, version}`. Mỗi request, API so `pv` trong token với version trong Redis (đọc cache, dưới 1 ms); lệch thì từ chối với mã `401 perm_stale`, giao diện tự làm mới token.

### 9.6. Mã mẫu

**Python (FastAPI):**

```python
from enum import IntFlag
from fastapi import Depends, HTTPException

class P(IntFlag):
    CASE_READ = 1 << 0
    CASE_CREATE = 1 << 1
    CASE_UPDATE = 1 << 2
    CASE_DELETE = 1 << 3
    IMAGE_UPLOAD = 1 << 4
    IMAGE_VIEW = 1 << 5
    IMAGE_DOWNLOAD_ORIGINAL = 1 << 6
    RESULT_VIEW = 1 << 7
    # ... sinh tự động từ permissions.json

def require(required: P):
    async def checker(user=Depends(current_user)):
        if (user.perm_mask & required) != required:
            raise HTTPException(status_code=403, detail="forbidden")
        return user
    return checker

@router.get("/cases/{case_id}/compare")
async def compare(case_id: str, user=Depends(require(P.RESULT_VIEW | P.COMPARE_VIEW))):
    case = await cases.find_one({"_id": case_id, "org_id": user.org_id})  # luôn kèm org_id
    ...
```

**TypeScript (Next.js, chỉ để ẩn/hiện giao diện; API vẫn là nơi quyết định):**

```ts
export const P = {
  CASE_READ: 1n << 0n,
  IMAGE_DOWNLOAD_ORIGINAL: 1n << 6n,
  REPORT_DOWNLOAD: 1n << 10n,
  ORG_USER_MANAGE: 1n << 13n,
} as const;

export const has = (maskHex: string, required: bigint) =>
  (BigInt(maskHex) & required) === required;

// {has(session.pm, P.IMAGE_DOWNLOAD_ORIGINAL) && <DownloadOriginalButton />}
```

### 9.7. Kiểm thử bắt buộc

| Test | Nội dung |
|---|---|
| Ma trận quyền | Mỗi endpoint × mỗi vai trò: kết quả 200/403 đúng bảng mục 8 |
| Đơn bit | Người chỉ có đúng bit cần thiết thì được; thiếu một bit thì 403 |
| Deny thắng grant | Bit vừa grant vừa deny → bị từ chối |
| Feature mask | Đơn vị tắt bit 6 → không ai trong đơn vị tải được ảnh gốc, kể cả `org_admin` |
| Leo thang | `org_admin` cấp bit 16–22 hoặc bit mình không có → 403; tự sửa quyền mình → 403 |
| Chéo đơn vị | Có đủ bit nhưng khác `org_id` → 404 (không tiết lộ ca tồn tại) |
| Thu hồi | Đổi quyền → request tiếp theo với token cũ bị từ chối `perm_stale` |
| Hỗ trợ tạm thời | Hết `expires_at` → mất quyền ngay; mọi lần dùng có audit |
| Sổ đăng ký | Bit không bị tái sử dụng; hằng số Python và TypeScript khớp `permissions.json` |

---

## 10. Cache và hiệu năng

| Tầng | Nội dung | Chính sách |
|---|---|---|
| Trình duyệt / CDN | Asset tĩnh của Next.js (JS, CSS, font, icon) | `public, max-age=31536000, immutable` |
| Next.js | Trang tĩnh (giới thiệu, hướng dẫn, điều khoản) | ISR, `revalidate` 300 s |
| Next.js | Mọi trang có dữ liệu ca/bệnh nhân | `no-store`, không cache chung |
| Redis cache | Danh sách ca theo đơn vị (trang đầu), kết quả + chỉ số theo `image_id`, thống kê admin | Key có `org_id`: `c:{org}:{kind}:{id}:v{n}`; TTL 5–15 phút; xóa theo tag khi ghi |
| Redis cache | Tile ảnh đã giảm kích thước cho trình xem | TTL 30 phút, giới hạn bộ nhớ, LRU |
| Trình duyệt | Ảnh ca bệnh | `private, no-store`; không lưu vào cache đĩa |

**Chống tính lại đồng thời:** khóa `SET lock:{key} NX EX 10` trước khi dựng lại cache.

**Tách Redis:** `redis-cache` (`allkeys-lru`) và `redis-queue` (`noeviction`, AOF) để cache đầy không làm mất job.

**Mục tiêu hiệu năng MVP (dự kiến, đo lại):** API đọc p95 < 300 ms; trang danh sách ca < 1.5 s; xử lý 1 ảnh trung vị < 60 s khi hàng đợi trống; hỗ trợ khoảng 20 người dùng đồng thời và vài trăm ảnh/ngày trên một GPU.

---

## 11. Vai trò R và xử lý lô (DuckDB/Polars, Spark tùy chọn)

### 11.1. R

| Tác vụ | Khi nào chạy | Đầu ra |
|---|---|---|
| Báo cáo PDF mỗi ca | Sau khi có kết quả hoặc khi bác sĩ bấm | PDF Quarto một trang, có tuyên bố miễn trừ và phiên bản mô hình |
| Giám sát phản hồi | Hằng tuần | Tỉ lệ "không dùng được" theo đơn vị/thiết bị/phiên bản mô hình, CI bootstrap theo ca; cảnh báo nếu vượt ngưỡng đặt trước |
| So sánh phiên bản mô hình | Khi chạy shadow | Báo cáo chênh lệch chỉ số và độ trùng mask giữa hai phiên bản |

Gói R: `plumber`, `mongolite`, `arrow`, `boot`, `dplyr`, `ggplot2`, `quarto`; khóa bằng `renv.lock`.

### 11.2. Job lô

| Job | Lịch | Ghi chú |
|---|---|---|
| `recompute_metrics` | Khi kích hoạt phiên bản mô hình mới hoặc đổi định nghĩa chỉ số | Chạy lại `vessel-metrics` trên toàn kho (multiprocessing với DuckDB/Polars; `mapInPandas` nếu dùng Spark) |
| `usage_rollup` | Hằng ngày | Số ca/ảnh/job theo đơn vị, thời gian xử lý, tỉ lệ lỗi → Parquet cho R và dashboard |
| `input_drift` | Hằng tuần | Phân bố kích thước, độ sáng, điểm QC, thiết bị; so với phân bố tập huấn luyện |

Mặc định các job chạy trong dịch vụ `analytics` (CPU) bằng DuckDB/Polars, nhận job qua hàng đợi `q:analytics`. Spark dùng cùng hợp đồng dữ liệu và chỉ bật khi đạt ngưỡng ở §3.2; MVP ra mắt không phụ thuộc Spark.

---

## 12. Đóng gói Docker

### 12.1. Cấu trúc repo

```text
rop-vessel/
├── docker-compose.yml
├── docker-compose.override.yml     # dev: hot reload, mở port debug
├── .env.example
├── nginx/default.conf
├── web/                            # Next.js
├── api/                            # FastAPI
├── worker/                         # Inference worker (GPU)
├── analytics/                      # dịch vụ job lô: DuckDB/Polars (mặc định), adapter Spark
├── packages/vessel-metrics/        # mã tính chỉ số dùng chung worker + analytics + Spark
├── rstats/                         # R Plumber + Quarto (renv.lock)
├── spark/jobs/                     # PySpark jobs
├── models/                         # không commit; mount chỉ đọc
├── mongo/keyfile                   # không commit; tạo bằng openssl, quyền 400
└── scripts/{backup_mongo.sh,restore_mongo.sh,mongo-init.js,seed_dev.py}
```

### 12.2. `docker-compose.yml` (khung)

> Thẻ image là ví dụ; ghim phiên bản cụ thể và digest sau khi kiểm tra tương thích, đặc biệt CUDA/PyTorch/`mamba-ssm` với driver máy chủ.

```yaml
name: rop-vessel

x-restart: &restart
  restart: unless-stopped

x-mongo-env: &mongo-env
  MONGO_URI: mongodb://${MONGO_APP_USER}:${MONGO_APP_PASSWORD}@mongo:27017/ropvessel?authSource=ropvessel&replicaSet=rs0

services:
  nginx:
    image: nginx:1.27-alpine
    <<: *restart
    ports: ["80:80", "443:443"]
    volumes:
      - ./nginx/default.conf:/etc/nginx/conf.d/default.conf:ro
      - ./certs:/etc/nginx/certs:ro
    depends_on: [web, api]
    networks: [edge]

  web:
    build: ./web
    <<: *restart
    environment:
      API_INTERNAL_URL: http://api:8000
      AUTH_SECRET: ${AUTH_SECRET}
    depends_on:
      api: { condition: service_healthy }
    networks: [edge]

  api:
    build: ./api
    <<: *restart
    environment:
      <<: *mongo-env
      REDIS_CACHE_URL: redis://:${REDIS_PASSWORD}@redis-cache:6379/0
      REDIS_QUEUE_URL: redis://:${REDIS_PASSWORD}@redis-queue:6379/0
      JWT_SECRET: ${JWT_SECRET}
      FILE_SIGNING_KEY: ${FILE_SIGNING_KEY}
      STORAGE_ROOT: /data
    volumes:
      - data:/data
    depends_on:
      mongo: { condition: service_healthy }
      redis-cache: { condition: service_healthy }
      redis-queue: { condition: service_healthy }
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/v1/health')"]
      interval: 15s
      retries: 5
    networks: [edge, backend]

  worker:
    build: ./worker
    <<: *restart
    environment:
      <<: *mongo-env
      REDIS_QUEUE_URL: redis://:${REDIS_PASSWORD}@redis-queue:6379/0
      STORAGE_ROOT: /data
      MODEL_DIR: /models
    volumes:
      - data:/data
      - ./models:/models:ro
    deploy:
      resources:
        reservations:
          devices: [{ driver: nvidia, count: 1, capabilities: [gpu] }]
    depends_on: [mongo, redis-queue]
    networks: [backend]

  analytics:
    build: ./analytics
    <<: *restart
    environment:
      <<: *mongo-env
      REDIS_QUEUE_URL: redis://:${REDIS_PASSWORD}@redis-queue:6379/0
      BATCH_ENGINE: ${BATCH_ENGINE:-duckdb}      # duckdb | spark
      SPARK_MASTER_URL: spark://spark-master:7077
    volumes:
      - data:/data:ro
      - datalake:/datalake
    depends_on: [mongo, redis-queue]
    networks: [backend]

  rstats:
    build: ./rstats
    <<: *restart
    environment:
      <<: *mongo-env
      REDIS_QUEUE_URL: redis://:${REDIS_PASSWORD}@redis-queue:6379/0
      STORAGE_ROOT: /data
    volumes:
      - data:/data
      - datalake:/datalake:ro
    depends_on: [mongo, redis-queue]
    networks: [backend]

  mongo:
    image: mongo:8.0
    <<: *restart
    # Replica set 1 node để có transaction; bật xác thực nên bắt buộc keyFile
    command: ["--replSet", "rs0", "--bind_ip_all", "--keyFile", "/etc/mongo/keyfile"]
    environment:
      MONGO_INITDB_ROOT_USERNAME: ${MONGO_ROOT_USER}
      MONGO_INITDB_ROOT_PASSWORD: ${MONGO_ROOT_PASSWORD}
    volumes:
      - mongo-data:/data/db
      - ./mongo/keyfile:/etc/mongo/keyfile:ro
      - ./scripts/mongo-init.js:/docker-entrypoint-initdb.d/init.js:ro   # user ứng dụng, validator, index
    healthcheck:
      # Lần đầu: khởi tạo replica set; các lần sau: kiểm tra trạng thái PRIMARY
      test: ["CMD-SHELL", "mongosh -u \"$$MONGO_INITDB_ROOT_USERNAME\" -p \"$$MONGO_INITDB_ROOT_PASSWORD\" --authenticationDatabase admin --quiet --eval \"try { rs.status().myState === 1 ? 1 : 0 } catch (e) { rs.initiate({_id: 'rs0', members: [{_id: 0, host: 'mongo:27017'}]}).ok }\" | grep -q 1"]
      interval: 10s
      start_period: 30s
      retries: 10
    networks: [backend]

  redis-cache:
    image: redis:7-alpine
    <<: *restart
    command: ["redis-server", "/usr/local/etc/redis/redis.conf"]
    volumes:
      - ./redis/cache.conf:/usr/local/etc/redis/redis.conf:ro   # maxmemory 512mb, allkeys-lru, requirepass
    healthcheck:
      test: ["CMD-SHELL", "redis-cli -a \"$$REDIS_PASSWORD\" ping"]
      interval: 15s
    environment:
      REDIS_PASSWORD: ${REDIS_PASSWORD}
    networks: [backend]

  redis-queue:
    image: redis:7-alpine
    <<: *restart
    command: ["redis-server", "/usr/local/etc/redis/redis.conf"]
    volumes:
      - ./redis/queue.conf:/usr/local/etc/redis/redis.conf:ro   # appendonly yes, noeviction, requirepass
      - redis-queue-data:/data
    healthcheck:
      test: ["CMD-SHELL", "redis-cli -a \"$$REDIS_PASSWORD\" ping"]
      interval: 15s
    environment:
      REDIS_PASSWORD: ${REDIS_PASSWORD}
    networks: [backend]

  spark-master:
    build: ./spark
    profiles: ["spark"]
    command: ["/opt/spark/bin/spark-class", "org.apache.spark.deploy.master.Master"]
    volumes: [datalake:/datalake, data:/data:ro]
    networks: [backend]

  spark-worker:
    build: ./spark
    profiles: ["spark"]
    command: ["/opt/spark/bin/spark-class", "org.apache.spark.deploy.worker.Worker", "spark://spark-master:7077"]
    environment:
      SPARK_WORKER_CORES: "2"
      SPARK_WORKER_MEMORY: "4g"
    volumes: [datalake:/datalake, data:/data:ro]
    depends_on: [spark-master]
    networks: [backend]

volumes:
  mongo-data:
  redis-queue-data:
  data:        # đặt trên phân vùng đĩa đã mã hóa (LUKS/BitLocker) của máy chủ
  datalake:

networks:
  edge:
  backend:
    internal: true
```

**Tạo keyFile cho Mongo** (trên máy chủ Linux, trước lần chạy đầu): `openssl rand -base64 756 > mongo/keyfile`, `chmod 400 mongo/keyfile`, `chown 999:999 mongo/keyfile` (UID của user `mongodb` trong image chính thức). Host của member là `mongo:27017` nên chỉ các container trong mạng Docker kết nối được bằng `replicaSet=rs0`; công cụ quản trị từ ngoài dùng `directConnection=true` qua cổng được mở tạm.

`web` chỉ nằm ở mạng `edge` và gọi `api`; `api` nối cả hai mạng; Mongo, Redis, worker, R, Spark chỉ ở mạng `backend` nội bộ.

### 12.3. Dockerfile mẫu

**Next.js** (`output: "standalone"`):

```dockerfile
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
RUN addgroup -S app && adduser -S app -G app
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER app
EXPOSE 3000
CMD ["node", "server.js"]
```

**FastAPI:**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml ./
RUN pip install --no-cache-dir .
COPY app ./app
RUN useradd -m app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
```

**Inference worker (GPU):** dựng từ ảnh nền PyTorch có CUDA khớp driver máy chủ, cài `mamba-ssm` từ wheel đã ghim (giống cổng G0 của đề cương), cài `packages/vessel-metrics`, chạy user không phải root. Kiểm tra lúc khởi động: tải mô hình, so SHA256, chạy một ảnh mẫu, so đầu ra với kết quả tham chiếu trong ngưỡng sai số; sai thì container báo không sẵn sàng.

**R:**

```dockerfile
FROM rocker/r-ver:4.4
RUN apt-get update && apt-get install -y --no-install-recommends \
      libcurl4-openssl-dev libssl-dev libsasl2-dev pandoc \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY renv.lock ./
RUN R -e "install.packages('renv'); renv::restore()"
COPY . .
EXPOSE 8001
CMD ["R", "-e", "pr <- plumber::plumb('plumber.R'); pr$run(host='0.0.0.0', port=8001)"]
```

Cần cài thêm Quarto CLI trong image để render PDF.

**Spark:**

```dockerfile
FROM apache/spark:3.5.3-python3
USER root
COPY packages/vessel-metrics /tmp/vessel-metrics
RUN pip install --no-cache-dir pandas pyarrow numpy scikit-image /tmp/vessel-metrics
COPY spark/jobs /opt/jobs
USER spark
```

Kết nối Mongo bằng MongoDB Spark Connector, thêm khi `spark-submit --packages` với phiên bản khớp Spark/Scala. Chỉ build image này khi bật profile `spark`.

**Analytics (mặc định):** dựng từ `python:3.12-slim`, cài `duckdb`, `polars`, `pyarrow`, `pymongo` và `packages/vessel-metrics`; chạy user không phải root, không cần GPU.

### 12.4. Lệnh vận hành

```powershell
Copy-Item .env.example .env
```

```powershell
docker compose up -d --build
```

```powershell
# Chỉ khi đạt ngưỡng ở §3.2
$env:BATCH_ENGINE = "spark"; docker compose --profile spark up -d
```

```powershell
docker compose logs -f api worker
```

Máy chủ cần cài NVIDIA driver và NVIDIA Container Toolkit để worker dùng được GPU.

---

## 13. Bảo mật, quyền riêng tư và tuân thủ

| Hạng mục | Biện pháp MVP |
|---|---|
| Tối thiểu hóa dữ liệu | Chỉ mã ca giả danh, tuổi thai, ngày khám; không họ tên/ngày sinh/số hồ sơ. Bảng nối mã ca ↔ bệnh nhân **chỉ nằm ở bệnh viện**, không đưa lên hệ thống |
| Ảnh | Xóa EXIF/XMP/tEXt khi tải lên mà không mã hóa lại ảnh; tệp ở kho mã hóa, chỉ phục vụ qua URL ký có hạn (§7.1); cảnh báo nếu ảnh có chữ in tên bệnh nhân (nhiều máy chụp in thông tin lên ảnh) và yêu cầu cắt bỏ trước khi tải |
| Cơ sở pháp lý | Thỏa thuận thử nghiệm với từng đơn vị; phê duyệt đạo đức nếu dữ liệu dùng cho nghiên cứu; cờ `consent_research_use` theo ca, mặc định `false` |
| Xác thực | Tài khoản do admin cấp, mật khẩu argon2id, TOTP cho bác sĩ và admin, khóa tạm sau 5 lần sai, phiên hết hạn sau 30 phút không hoạt động |
| Phân quyền | Phân quyền nhị phân (bitmask) theo §9: vai trò → mask, grant/deny từng bit, `feature_mask` đơn vị, chống leo thang quyền, thu hồi tức thì qua `perm_version`; kết hợp cô lập theo `org_id`; `sys_admin` không xem ca bệnh trừ khi đơn vị cấp quyền hỗ trợ tạm thời |
| Mã hóa | TLS cho mọi kết nối ngoài; volume dữ liệu và bản sao lưu được mã hóa; bí mật TOTP mã hóa trong DB |
| Mạng | Chỉ Nginx mở cổng; Mongo/Redis có xác thực, chỉ ở mạng nội bộ |
| Upload | Giới hạn kích thước, kiểm tra magic bytes, chỉ nhận JPG/PNG/TIFF |
| Ghi nhật ký | Audit log mọi lần xem/tải/xóa ca; log ứng dụng không chứa ảnh hay mã ca dạng rõ |
| Sao lưu | `mongodump` + sao chép kho tệp hằng ngày, mã hóa, giữ 7 ngày + 4 tuần; diễn tập khôi phục mỗi tháng; đối soát Mongo ↔ kho tệp hằng tuần (§7.1.4) |
| Lưu giữ và xóa | Thời hạn lưu theo thỏa thuận từng đơn vị; job tự xóa khi hết hạn; xóa theo yêu cầu |
| Sự cố | Quy trình báo cáo sự cố dữ liệu: phát hiện, cô lập, thông báo đơn vị và cơ quan có thẩm quyền theo thời hạn luật định |
| Pháp lý thiết bị y tế | Trước khi mở rộng ra ngoài thử nghiệm: xác định phân loại phần mềm, hồ sơ kỹ thuật, quản lý rủi ro (tham khảo ISO 14971, IEC 62304) |

---

## 14. Giám sát và vận hành

- **Log:** JSON có `request_id` xuyên suốt Next.js → API → worker → R.
- **Chỉ số vận hành:** độ dài hàng đợi, thời gian xử lý mỗi ảnh, tỉ lệ job lỗi, GPU memory, tỉ lệ trúng cache; Prometheus + Grafana (có thể thêm sau tuần 8).
- **Chỉ số chất lượng mô hình:** tỉ lệ phản hồi "không dùng được", tỉ lệ cảnh báo OOD, tỉ lệ ảnh QC kém, theo đơn vị và thiết bị (R + Spark).
- **Cảnh báo:** hàng đợi > 50 job hoặc job chờ > 10 phút; worker không sẵn sàng; đĩa > 80%; tỉ lệ "không dùng được" tăng vượt ngưỡng đặt trước.
- **CI/CD:** lint + test (pytest, testthat, Vitest, Playwright E2E, ma trận test phân quyền nhị phân và chéo đơn vị §9.7, kiểm tra sổ đăng ký bit không bị đổi nghĩa) → build image → quét lỗ hổng (Trivy) → triển khai staging → duyệt tay → production.
- **Hỗ trợ người dùng:** nút "Báo lỗi" trong giao diện gửi kèm `request_id`, không gửi ảnh.

---

## 15. Hạ tầng MVP (ước lượng, cần đo lại)

| Thành phần | Cấu hình dự kiến |
|---|---|
| Máy chủ production | 8 vCPU, 32 GB RAM, 500 GB SSD (mã hóa), 1 GPU NVIDIA ≥ 16 GB VRAM |
| Staging | Cấu hình nhỏ hơn; có thể dùng chung GPU theo lịch hoặc chạy backend CPU dự phòng |
| Sao lưu | Ổ/lưu trữ ngoài máy chủ, mã hóa |
| Tên miền + TLS | Chứng chỉ tự động gia hạn |

Vị trí đặt máy chủ (trong bệnh viện hay trung tâm dữ liệu/cloud trong nước) cần chốt theo yêu cầu lưu trữ dữ liệu của đơn vị thử nghiệm.

---

## 16. Lộ trình MVP (12 tuần dự kiến)

| Tuần | Công việc | Kết quả |
|---|---|---|
| 1 | Chốt phạm vi với 1–2 đơn vị thử nghiệm; khung pháp lý (thỏa thuận, đạo đức); repo, Compose, CI | Biên bản phạm vi; `docker compose up` chạy được |
| 2–3 | FastAPI + Mongo replica set: đơn vị, người dùng, ca, ảnh, lớp repository bắt buộc `org_id`, `$jsonSchema` validator, transaction xóa ca + outbox, audit; đăng nhập + TOTP; sổ đăng ký bit quyền, mask vai trò, grant/deny, thu hồi qua Redis | API có ma trận test phân quyền (§9.7) |
| 4–5 | Next.js: đăng nhập, danh sách ca, tạo ca, tải ảnh (xóa metadata, SHA256, thumbnail/preview theo §7.1), trình xem ảnh ghép lớp phủ phía trình duyệt | UI kỹ thuật viên |
| 6–7 | Worker GPU: QC, mô hình baseline, chỉ số mạch, lưu mask/prob/uncert PNG và Parquet theo §7.1, hàng đợi Redis, SSE | Kết quả hiển thị trên UI |
| 8 | R: báo cáo PDF, giám sát phản hồi; phản hồi của bác sĩ | Báo cáo tải được |
| 9 | Quản trị mô hình (shadow, kích hoạt, rollback), so sánh hai lần khám | Trang admin |
| 10 | Bảo mật: kiểm thử xâm nhập cơ bản, sao lưu/khôi phục, giám sát; dịch vụ `analytics` DuckDB/Polars; adapter Spark + test đối chiếu engine (tùy chọn) | Checklist bảo mật đạt; job lô chạy được |
| 11 | Thử nghiệm nội bộ với ảnh công khai đã khử định danh; sửa lỗi; tài liệu hướng dẫn | Bản staging ổn định |
| 12 | Ra mắt thử nghiệm có kiểm soát tại đơn vị đối tác; thu phản hồi | MVP vận hành |

---

## 17. Rủi ro và phương án

| Rủi ro | Mức | Phương án |
|---|---|---|
| Người dùng hiểu kết quả là chẩn đoán | Cao | Tuyên bố miễn trừ trên mọi trang và PDF; không hiển thị kết luận ROP/plus; đào tạo người dùng; chỉ triển khai trong thử nghiệm có kiểm soát |
| Mô hình chưa kiểm chứng, sai trên thiết bị lạ | Cao | Dùng baseline đã kiểm chứng tốt nhất; cảnh báo OOD; thu phản hồi; chỉ đổi mô hình qua shadow + duyệt |
| Lộ dữ liệu bệnh nhân | Cao | Giả danh hóa, cô lập đơn vị, mã hóa, audit, test truy cập chéo, xóa EXIF và chữ trên ảnh |
| Vướng quy định thiết bị y tế/bảo vệ dữ liệu | Cao | Tham vấn pháp chế từ tuần 1; giới hạn phạm vi thử nghiệm; hồ sơ quản lý rủi ro |
| Không có GPU hoặc `mamba-ssm` lỗi | Trung bình | Ghim môi trường, kiểm tra khởi động; backend CPU dự phòng; baseline không cần Mamba |
| Quá nhiều công nghệ cho MVP | Trung bình | Spark tắt mặc định, DuckDB/Polars chạy job lô; ngưỡng bật Spark đo được (§3.2); R chỉ báo cáo và giám sát |
| Mongo thiếu ràng buộc quan hệ, dữ liệu mồ côi hoặc truy cập chéo đơn vị | Cao | Replica set + transaction, outbox xóa tệp, lớp repository bắt buộc `org_id`, `$jsonSchema` strict, test chéo đơn vị (§3.1) |
| Kết quả lệch khi chuyển engine DuckDB ↔ Spark | Thấp | Hợp đồng dữ liệu chung, `vessel-metrics` dùng chung, test đối chiếu engine |
| Một máy chủ là điểm lỗi duy nhất | Trung bình | Sao lưu hằng ngày, diễn tập khôi phục, cam kết mức dịch vụ phù hợp với thử nghiệm; HA: thêm member cho replica set `rs0` đã có (không đổi code), nhiều worker ở giai đoạn sau |
| Người dùng không quay lại | Trung bình | Phỏng vấn người dùng hằng tuần; đo G1–G5; ưu tiên chức năng theo phản hồi |

---

## 18. Sau MVP

1. Thêm 2 member cho replica set `rs0` (3 node, có bầu chọn PRIMARY tự động), Redis Sentinel, nhiều worker GPU, object storage S3-compatible; bật Spark khi đạt ngưỡng §3.2.
2. Nhận DICOM, tích hợp PACS/HIS.
3. Đăng ký ảnh giữa các lần khám, theo dõi tiến triển theo thời gian.
4. Mô hình RoP-SR-Mamba sau khi qua kiểm chứng ngoài; nghiên cứu riêng cho chỉ số hỗ trợ đánh giá plus disease.
5. Hồ sơ pháp lý thiết bị y tế nếu sản phẩm thương mại hóa.

---

## 19. Quyết định cần chốt trước khi bắt đầu

1. Đơn vị y tế đối tác thử nghiệm và người phụ trách lâm sàng.
2. Nơi đặt máy chủ và yêu cầu lưu trữ dữ liệu của đơn vị.
3. Mô hình dùng cho bản đầu: baseline nào, kết quả kiểm chứng ra sao.
4. Thời hạn lưu dữ liệu và có xin đồng ý dùng dữ liệu cho nghiên cứu hay không.
5. Xác nhận ngưỡng bật Spark ở §3.2 (mặc định: ra mắt không bật Spark).
