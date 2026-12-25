# API cục bộ

FastAPI cho prototype (đề tài §6.14, §6.14.1; phân quyền theo `DE_XUAT_HE_THONG_WEBSITE.md` §9). Chạy trong container `api` của `docker/compose.yaml`.

| Route | Quyền cần | Cache Redis |
|---|---|---|
| `GET /me` | đã đăng nhập | không cache; đơn vị và tên các quyền |
| `GET /dev/users`, `POST /dev/login` | không | chỉ có khi `DEV_LOGIN=1`; đăng nhập giả lập bằng tên người dùng mô phỏng. Chỉ trả lời khi gọi qua `localhost`, từ chối khởi động trên Lambda, ECS; không chặn được máy khác trong mạng nếu API nghe ở `0.0.0.0` |
| `GET /jobs/{id}` | `RESULT_VIEW` | `job:{id}:v1`, 10 s khi đang chạy, 1 giờ khi xong |
| `POST /predict` | `RESULT_RERUN` | không cache; 1–20 ảnh, trả 202 và `job_id` |
| `POST /uploads` | `IMAGE_UPLOAD`, thêm `CASE_UPDATE` nếu gán ca | không cache; 1–20 ảnh, trả đường dẫn ghi sống 5 phút; tối đa 30 yêu cầu mỗi phút |
| `GET /uploads` | `IMAGE_UPLOAD` | không cache; 100 ảnh gần nhất người gọi tải trong 30 ngày, cùng ảnh cũ hơn chưa có dự đoán |
| `POST /uploads/predict` | `IMAGE_UPLOAD` | không cache; dự đoán lần đầu cho ảnh vừa tải |
| `POST /images/{id}/gradcam` | `RESULT_VIEW` | không cache; 202 và `job_id`, hoặc 200 nếu đã có |
| `GET /images/{id}/gradcam` | `RESULT_VIEW` | không cache; đường dẫn S3 tạm, hết hạn sau 5 phút |
| `GET /images/{id}` | `IMAGE_VIEW`, `RESULT_VIEW` | không cache; đường dẫn tạm tới bản xem 512 px (`preview`, để trống khi không có kho tệp), không trả ảnh gốc |
| `GET /images/{id}/prediction` | `RESULT_VIEW` | `pred:{org}:{image_id}:{model_version}`, 1 giờ; `model:active` 5 phút |
| `GET /images/{id}/lineage` | `RESULT_VIEW` | `model:active` 5 phút; `?model_version=` để xem dự đoán của mô hình cũ |
| `GET /images/{id}/similar` | `IMAGE_VIEW`, `RESULT_VIEW` | không cache; `?k=` 1–50 (mặc định 10), `?include_same_patient=true` |
| `GET /cases/{id}/timeline` | `CASE_READ`, `RESULT_VIEW`, `COMPARE_VIEW` | không cache |
| `GET /orgs/{org}/cases` | `CASE_READ` | `cases:{org}:p1:v{n}`, 5 phút; tạo/sửa ca tăng `cases_ver:{org}` |
| `GET /orgs/{org}/patients` | `CASE_READ` | không cache; `?min_visits=` (mặc định 2), `?limit=`; không trả mã bệnh nhân |
| `GET /orgs/{org}/dashboard` | `ORG_STATS_VIEW` | `dash:...`, 5 phút, nạp lại kiểu single-flight (`lock:fill:{key}`) |
| `GET /orgs/{org}/live` | `ORG_STATS_VIEW` | chỉ đọc bộ đếm `live:{org}:{phút}`, không đọc MongoDB; `?minutes=` 1–60 (mặc định 15); Redis lỗi trả 503 `live_unavailable`; `drift_watched` sai nghĩa là đơn vị không được theo dõi drift |
| `GET /orgs/{org}/drift` | `ORG_STATS_VIEW` | chỉ đọc Redis: cửa sổ đang gom, tối đa 60 cửa sổ đã đóng (PSI, đặc trưng đang báo, số ảnh từng khoảng) và mốc so sánh; `watched` sai nghĩa là chưa có số liệu so sánh (chưa có mốc, 30 ngày qua không có ảnh nào được so, hoặc Redis vừa mất dữ liệu); Redis lỗi trả 503 `live_unavailable` |
| `GET /stats/shared` | `CROSS_ORG_AGGREGATE` | không cache; các bảng có thể hỏi, giá ε và ngân sách còn lại |
| `POST /stats/shared/{template}` | `CROSS_ORG_AGGREGATE` | không cache; `?year=` chỉ cho `cases_by_month`; `lock:eps:{user}` 60 s |
| `POST /orgs/{org}/users/{uid}/permissions` | `ORG_USER_MANAGE` | ghi MongoDB + audit, rồi xóa `perm:{uid}` |
| `GET /admin/models` | `MODEL_MANAGE` | không cache; trả `registry_version` và mô hình đang dùng |
| `POST /admin/models/{id}/activate` | `MODEL_ACTIVATE` | xóa `model:active` sau khi MongoDB commit |
| `GET /admin/system`, `GET /admin/data` | `SYSTEM_STATS_VIEW` | không cache |
| `GET /admin/jobs` | `JOB_ADMIN` | không cache; `?days=` 1–90, `?org=`, `?status=` |
| `POST /admin/jobs/{id}/cancel`, `/retry` | `JOB_ADMIN` | xóa `job:{id}:v1` |
| `GET /admin/users`, `PATCH /admin/users/{uid}` | `ORG_USER_MANAGE` trong đơn vị mình, hoặc `ORG_MANAGE` | xóa `perm:{uid}` sau khi commit |
| `GET /admin/orgs`, `PATCH /admin/orgs/{org}` | `ORG_MANAGE` | xóa `perm:` của mọi tài khoản trong đơn vị |
| `GET /admin/security` | `AUDIT_VIEW_ALL` | không cache |
| `GET /admin/audit` | `AUDIT_VIEW_ORG` trong đơn vị mình, hoặc `AUDIT_VIEW_ALL` | không cache; `?page=`, `?action=`, `?org=`, `?who=` |

- **Yêu cầu suy luận** (`POST /predict`, body `{"image_ids": [...]}`): mô hình chốt lúc nhận yêu cầu, đọc thẳng MongoDB. Có ảnh không thuộc đơn vị → 404 cho cả yêu cầu; có ảnh cách ly → 409; mô hình active là bản giả lập → 503 `model_not_servable`. Không có `QUEUE_URL` hoặc gửi hàng đợi lỗi → 503 `queue_unavailable`; nếu job đã tạo thì chuyển `failed`. Phần xử lý ở `services/inference`.
- **Tải ảnh lên** (`uploads.py`): trình duyệt khai SHA-256, cỡ, định dạng (JPG, PNG, TIFF, tối đa 25 MB), mắt; API trả đường dẫn PUT và các header phải gửi kèm. Tất cả nằm trong chữ ký cùng đơn vị và ca, nên không đổi được sau đó, và S3 tự so SHA-256. API không nhận tên tệp. Ingest xử lý xong thì ghi kết quả vào collection `uploads` (tự xóa sau 30 ngày nhờ index do `seed/mongo-init.js` tạo; database có từ trước thì chạy lại tệp này); quá 15 phút không có kết quả thì `state` là `lost`.
  - `POST /uploads/predict` chỉ chạy ảnh do chính người gọi tải, đã nạp xong và chưa có dự đoán của mô hình đang dùng. Nhờ vậy kỹ thuật viên có dự đoán lần đầu mà không cần `RESULT_RERUN`. Máy chủ không tự chạy: trang web gọi route này khi thấy ảnh đã nạp xong, nên đóng trang sớm thì ảnh chờ tới lần mở sau. `GET /uploads` chỉ nói đã có dự đoán hay chưa, không trả kết quả.
  - Ảnh trùng từng byte với ảnh của đơn vị khác không được thêm: `state` là `not_added`, không nói lý do. Người tải vẫn có thể đoán ra rằng ảnh đã có ở đâu đó trong hệ thống.
  - Trên AWS, bucket phải mở CORS cho trang web (`-c webOrigin`, xem `infra/README.md`). Ảnh xem trước cỡ lớn chỉ có sau khi job tiền xử lý chạy; dự đoán không phụ thuộc vào nó. Phần này mới kiểm trên máy, chưa chạy với S3 thật.
- **Truy vết** (`app/lineage.py`): từ một dự đoán về mô hình (`onnx_sha256`, SHA256 mã huấn luyện), `data_version` (tag, snapshot, checksum, commit) và SHA256 ảnh gốc. `complete` chỉ đúng khi mọi mắt xích có và khớp nhau, nếu không thì xem `problems`. `in_training_set` cho biết ảnh có nằm trong tập huấn luyện không; là `null` nếu ảnh đang mang cách chia khác phiên bản đó, hoặc không thuộc split nào (ảnh như vậy vẫn có thể trùng hay cùng bệnh nhân với một ảnh huấn luyện). So theo `split_version` nên chưa phát hiện được trường hợp J6 chạy lại cùng phiên bản trên dữ liệu đã đổi, hoặc với `SPLIT_SEED`, `EXTERNAL_SOURCE` khác. `current_label_mapping_version` là ánh xạ nhãn hiện tại của ảnh, không phải lúc tạo `data_version`. Cần chạy `spark/jobs/lineage_write_back.py` sau J8 và `j1_models.py`.
- **Ảnh tương tự** (`app/similar.py`): chỉ tìm trong đơn vị của người gọi; chưa trả số liệu gộp của đơn vị khác. Mặc định bỏ ảnh cùng bệnh nhân (để rà ảnh trùng thì bật `include_same_patient`); `same_patient` là `null` khi bộ dữ liệu không có mã bệnh nhân (HVDROPDB). Đơn vị, trạng thái và nhãn đọc lại từ `images` nên ảnh vừa bị loại không lọt ra dù vector còn. `VECTOR_SEARCH=atlas` dùng `$vectorSearch`, mặc định tính chính xác bằng numpy: mỗi lượt đọc mọi vector của đơn vị (0,2–0,3 s với 5.852 ảnh trên máy phát triển), nên mỗi tiến trình API chạy tối đa 2 lượt cùng lúc, chờ quá 1 giây thì trả 503 `search_busy`. Kết quả có thể ít hơn `k` khi `image_vectors` cũ hơn `images` nhiều; khi đó chạy lại `spark/jobs/vectors_write_back.py`. Nhánh Atlas mới kiểm bằng dữ liệu giả, chưa chạy trên cluster. Nhãn của ảnh lân cận không đủ để đoán bệnh, và ở cỡ này, với MongoDB cùng máy, chưa cần tìm gần đúng (chưa đo với Atlas M0): phần E16 trong `experiments/README.md`.
- **Dòng thời gian bệnh nhân** (`app/timeline.py`): từ một ca, trả mọi lượt khám của bệnh nhân đó trong đơn vị, kèm nhãn gộp từ ảnh và dự đoán của mô hình đang dùng.
  - Giá trị `null` là không biết, khác với `false`. Thể hung hãn nằm ở `aggressive_rop`, thường không có giai đoạn.
  - Mốc là lần đầu *thấy* trong dữ liệu, không phải thời điểm xảy ra: `first_rop`, `first_treated` (nguồn ghi đã điều trị laser; Ostrava không có mốc này vì nhãn "st.p. ROP" không nói đã điều trị hay tự thoái triển), `first_no_rop_after_rop` (mọi mắt từng có ROP đều đã được gán không ROP).
  - Cảnh báo khi dự đoán trên cùng mắt chuyển từ có ROP sang không ROP mà chưa lượt nào ghi điều trị (lượt chỉ có nhãn "st.p. ROP" của Ostrava không tính là đã điều trị). Chỉ để xem lại, vì ROP nhẹ có thể tự thoái triển.
  - Ostrava, FARFUM và HVDROPDB không ghi mắt (`eye_known` là `false`), nên mốc và cảnh báo khi đó so cả lượt khám.
  - `axis` là `pma` (Ostrava) hoặc `exam_date` (ROP-VL) tùy trường nào là số thật ở mọi lượt; `null` khi không trường nào đạt.
  - Không trả `patient_key`, cân nặng, giới tính. `case_code` của dữ liệu công khai có chứa mã bệnh nhân giả danh của bộ gốc. HVDROPDB không có mã bệnh nhân nên chỉ trả đúng ca được hỏi.
- **Thống kê chung giữa các đơn vị** (`app/shared_stats.py`): ba bảng có sẵn (`rop_rate_by_ga_bw`, `stage_by_device`, `cases_by_month`), chỉ gồm đơn vị có `share_aggregate`, cần ít nhất 3 đơn vị. Đây là minh họa kỹ thuật, không phải tuyên bố đạt chuẩn pháp lý.
  - Đơn vị được bảo vệ là một bệnh nhân: mỗi người góp nhiều nhất một ô trong mỗi bảng, số đếm cộng nhiễu Laplace của OpenDP. Bệnh nhân không có mã không được tính; người chưa rõ có ROP hay không không vào hai bảng về ROP.
  - Ô có ít hơn 5 bệnh nhân bị ẩn. Việc ẩn quyết định theo số đã có nhiễu nên ngưỡng cao hơn 5 (`shown_from`), và một ô thật chỉ có 4 người vẫn lọt ra với xác suất tối đa 1%. `count_margin_95` là sai số của `patients`, `rate_margin_95` là sai số của tỉ lệ ROP.
  - Mỗi bảng sinh nhiễu một lần mỗi tháng, lưu ở `privacy_releases` và dùng chung, nên hỏi lại hay nhiều người gộp kết quả không khử được nhiễu. Người gọi trả ε cho lần đầu trong tháng, ngân sách 2,0 mỗi tháng; hết thì 429 `privacy_budget_exhausted`. Tính lỗi sau khi đã trừ thì gọi lại không mất thêm.
  - Giới hạn: mỗi tháng, và mỗi lần danh sách đơn vị đổi, là một lần công bố mới nên mức lộ cộng dồn. Bảo vệ tính theo bệnh nhân, không giấu số liệu của cả đơn vị: điều kiện 3 đơn vị chỉ đếm đơn vị đồng ý, nên có ô hay có năm chỉ gồm người của một đơn vị (chặn theo dữ liệu thật thì chính việc chặn lại làm lộ); so hai bản trước và sau khi một đơn vị rút ra vẫn ước được số của đơn vị đó. Số liệu lấy từ MongoDB, chưa qua truy vấn Athena trên `gold`.
- **Kích hoạt mô hình cần hai người** (`app/registry.py`): người kích hoạt phải khác `uploaded_by`. Body `{"registry_version": n}` là số vừa thấy ở `GET /admin/models`; đã có người kích hoạt xen vào thì trả 409. Mô hình cũ chuyển `retired`, mô hình mới `active` và dòng audit nằm trong một transaction (cần replica set); index `one_active` chặn hai mô hình cùng active. Quay lui là kích hoạt lại phiên bản `retired`, cùng quy tắc. `lock:model:activate` chỉ tránh làm trùng: Redis tắt vẫn kích hoạt đúng. API có thể còn trả mô hình cũ tối đa 5 phút, khi một request ghi cache đúng lúc đang chuyển hoặc Redis lỗi nên không xóa được `model:active`. Khóa sót lại do Redis lỗi tự hết sau 30 s.
- **Quyền:** mỗi request `GET` đọc `perm:{user}` (`effective_mask`, `perm_version`; 15 phút) hoặc MongoDB. Token mang `pv`; lệch với `perm_version` → `401 perm_stale`, nên thu hồi quyền có hiệu lực ngay request kế tiếp. Yêu cầu làm thay đổi dữ liệu luôn đọc MongoDB. Redis lỗi đúng lúc phải xóa key thì tiến trình đó xóa bù sau; nếu API chạy nhiều tiến trình, tiến trình khác vẫn có thể cho *xem* theo quyền cũ tới khi token hết hạn, tối đa 15 phút. Thiếu bit → 403; bản ghi của đơn vị khác → 404.
- **Đổi quyền** (`app/access.py`): không ai đổi được quyền của chính mình; chỉ cấp thêm được quyền mình đang có và nằm trong `org_grantable`; vai trò `sys_admin` và các quyền hệ thống không gán được qua API. Người gửi kèm `perm_version` (hoặc `version` của đơn vị) đang thấy; đã có người đổi trước thì 409 `concurrent_change`. Thay đổi và dòng nhật ký nằm trong một transaction. Tắt tính năng của đơn vị thì quyền của mọi tài khoản trong đó được tính lại ngay; khóa đơn vị thì mọi tài khoản nhận 401 `org_locked`. Người làm bị thu hồi quyền giữa chừng thì việc đang làm bị từ chối. Quản trị đơn vị gán vai trò và gỡ phần chặn mà không cần tự mình có các quyền đó; giới hạn "chỉ quyền mình đang có" chỉ áp dụng cho phần cấp thêm.
- **Quản trị job** (`app/ops.py`): hủy thì bên suy luận bỏ qua các tin còn lại; chạy lại chỉ gửi các ảnh chưa có kết quả, đúng mô hình lúc gửi. Job giả lập không hủy hay chạy lại được. Thời gian tính từ lần gửi gần nhất tới lúc xong. Câu trả lời không có mã ca, mã ảnh hay email.
- **Điều cần rà về bảo mật** (`GET /admin/security`): chỉ kiểm những gì đọc được trong MongoDB và cấu hình của API, không thay cho kiểm tra IAM, mạng hay phụ thuộc. Quyền hỗ trợ (`support_grants`) mới được liệt kê, chưa route nào mở ca theo quyền đó.
- **Rate limit:** `rl:{user}:{route}:{phút}` bằng `INCR` + `EXPIRE`, mặc định 120 request/phút (`RATE_LIMIT_PER_MIN`).
- **Redis chỉ là cache:** lỗi Redis coi như trượt cache, API đọc MongoDB. Sau một lỗi, API bỏ qua Redis ít nhất 5 s (lâu hơn nếu lần lỗi chậm). Đo trên prototype: request đầu tiên sau khi tắt container Redis mất 8 s (chờ tra DNS tên `redis`), các request sau khoảng 7 ms.
- **Khóa phân tán** (`app/locks.py`): `SET NX PX` + `INCR fence` trong một script Lua; nhả và gia hạn đều so token. Tính đúng do MongoDB giữ bằng `fenced_update` (`last_fence`).
- **Token giả lập:** người dùng mô phỏng không có mật khẩu. `python -m services.api.mint_token <user_id>` in token; trang web dùng `POST /dev/login`, chỉ mở khi `DEV_LOGIN=1`.

Test chạy trên bản sao `rop_api_test` (không đụng `rop_ops`) và Redis DB 15. Có test ép khóa hết hạn giữa chừng: tiến trình cũ ghi với fence cũ bị MongoDB từ chối.
