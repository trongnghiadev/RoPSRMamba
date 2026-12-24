# API cục bộ

FastAPI cho prototype (đề tài §6.14, §6.14.1; phân quyền theo `DE_XUAT_HE_THONG_WEBSITE.md` §9). Chạy trong container `api` của `docker/compose.yaml`.

| Route | Quyền cần | Cache Redis |
|---|---|---|
| `GET /jobs/{id}` | `RESULT_VIEW` | `job:{id}:v1`, 10 s khi đang chạy, 1 giờ khi xong |
| `POST /predict` | `RESULT_RERUN` | không cache; 1–20 ảnh, trả 202 và `job_id` |
| `POST /images/{id}/gradcam` | `RESULT_VIEW` | không cache; 202 và `job_id`, hoặc 200 nếu đã có |
| `GET /images/{id}/gradcam` | `RESULT_VIEW` | không cache; đường dẫn S3 tạm, hết hạn sau 5 phút |
| `GET /images/{id}/prediction` | `RESULT_VIEW` | `pred:{org}:{image_id}:{model_version}`, 1 giờ; `model:active` 5 phút |
| `GET /images/{id}/lineage` | `RESULT_VIEW` | `model:active` 5 phút; `?model_version=` để xem dự đoán của mô hình cũ |
| `GET /images/{id}/similar` | `IMAGE_VIEW`, `RESULT_VIEW` | không cache; `?k=` 1–50 (mặc định 10), `?include_same_patient=true` |
| `GET /cases/{id}/timeline` | `CASE_READ`, `RESULT_VIEW`, `COMPARE_VIEW` | không cache |
| `GET /orgs/{org}/cases` | `CASE_READ` | `cases:{org}:p1:v{n}`, 5 phút; tạo/sửa ca tăng `cases_ver:{org}` |
| `GET /orgs/{org}/dashboard` | `ORG_STATS_VIEW` | `dash:...`, 5 phút, nạp lại kiểu single-flight (`lock:fill:{key}`) |
| `GET /orgs/{org}/live` | `ORG_STATS_VIEW` | chỉ đọc bộ đếm `live:{org}:{phút}`, không đọc MongoDB; `?minutes=` 1–60 (mặc định 15); Redis lỗi trả 503 `live_unavailable` |
| `POST /orgs/{org}/users/{uid}/permissions` | `ORG_USER_MANAGE` | ghi MongoDB + audit, rồi xóa `perm:{uid}` |
| `GET /admin/models` | `MODEL_MANAGE` | không cache; trả `registry_version` và mô hình đang dùng |
| `POST /admin/models/{id}/activate` | `MODEL_ACTIVATE` | xóa `model:active` sau khi MongoDB commit |

- **Yêu cầu suy luận** (`POST /predict`, body `{"image_ids": [...]}`): mô hình chốt lúc nhận yêu cầu, đọc thẳng MongoDB. Có ảnh không thuộc đơn vị → 404 cho cả yêu cầu; có ảnh cách ly → 409; mô hình active là bản giả lập → 503 `model_not_servable`. Không có `QUEUE_URL` hoặc gửi hàng đợi lỗi → 503 `queue_unavailable`; nếu job đã tạo thì chuyển `failed`. Phần xử lý ở `services/inference`.
- **Truy vết** (`app/lineage.py`): từ một dự đoán về mô hình (`onnx_sha256`, SHA256 mã huấn luyện), `data_version` (tag, snapshot, checksum, commit) và SHA256 ảnh gốc. `complete` chỉ đúng khi mọi mắt xích có và khớp nhau, nếu không thì xem `problems`. `in_training_set` cho biết ảnh có nằm trong tập huấn luyện không; là `null` nếu ảnh đang mang cách chia khác phiên bản đó, hoặc không thuộc split nào (ảnh như vậy vẫn có thể trùng hay cùng bệnh nhân với một ảnh huấn luyện). So theo `split_version` nên chưa phát hiện được trường hợp J6 chạy lại cùng phiên bản trên dữ liệu đã đổi, hoặc với `SPLIT_SEED`, `EXTERNAL_SOURCE` khác. `current_label_mapping_version` là ánh xạ nhãn hiện tại của ảnh, không phải lúc tạo `data_version`. Cần chạy `spark/jobs/lineage_write_back.py` sau J8 và `j1_models.py`.
- **Ảnh tương tự** (`app/similar.py`): chỉ tìm trong đơn vị của người gọi; chưa trả số liệu gộp của đơn vị khác. Mặc định bỏ ảnh cùng bệnh nhân (để rà ảnh trùng thì bật `include_same_patient`); `same_patient` là `null` khi bộ dữ liệu không có mã bệnh nhân (HVDROPDB). Đơn vị, trạng thái và nhãn đọc lại từ `images` nên ảnh vừa bị loại không lọt ra dù vector còn. `VECTOR_SEARCH=atlas` dùng `$vectorSearch`, mặc định tính chính xác bằng numpy: mỗi lượt đọc mọi vector của đơn vị (0,2–0,3 s với 5.852 ảnh trên máy phát triển), nên mỗi tiến trình API chạy tối đa 2 lượt cùng lúc, chờ quá 1 giây thì trả 503 `search_busy`. Kết quả có thể ít hơn `k` khi `image_vectors` cũ hơn `images` nhiều; khi đó chạy lại `spark/jobs/vectors_write_back.py`. Nhánh Atlas mới kiểm bằng dữ liệu giả, chưa chạy trên cluster.
- **Dòng thời gian bệnh nhân** (`app/timeline.py`): từ một ca, trả mọi lượt khám của bệnh nhân đó trong đơn vị, kèm nhãn gộp từ ảnh và dự đoán của mô hình đang dùng.
  - Giá trị `null` là không biết, khác với `false`. Thể hung hãn nằm ở `aggressive_rop`, thường không có giai đoạn.
  - Mốc là lần đầu *thấy* trong dữ liệu, không phải thời điểm xảy ra: `first_rop`, `first_treated` (nguồn ghi đã điều trị laser; Ostrava không có mốc này vì nhãn "st.p. ROP" không nói đã điều trị hay tự thoái triển), `first_no_rop_after_rop` (mọi mắt từng có ROP đều đã được gán không ROP).
  - Cảnh báo khi dự đoán trên cùng mắt chuyển từ có ROP sang không ROP mà chưa lượt nào ghi điều trị (lượt chỉ có nhãn "st.p. ROP" của Ostrava không tính là đã điều trị). Chỉ để xem lại, vì ROP nhẹ có thể tự thoái triển.
  - Ostrava, FARFUM và HVDROPDB không ghi mắt (`eye_known` là `false`), nên mốc và cảnh báo khi đó so cả lượt khám.
  - `axis` là `pma` (Ostrava) hoặc `exam_date` (ROP-VL) tùy trường nào là số thật ở mọi lượt; `null` khi không trường nào đạt.
  - Không trả `patient_key`, cân nặng, giới tính. `case_code` của dữ liệu công khai có chứa mã bệnh nhân giả danh của bộ gốc. HVDROPDB không có mã bệnh nhân nên chỉ trả đúng ca được hỏi.
- **Kích hoạt mô hình cần hai người** (`app/registry.py`): người kích hoạt phải khác `uploaded_by`. Body `{"registry_version": n}` là số vừa thấy ở `GET /admin/models`; đã có người kích hoạt xen vào thì trả 409. Mô hình cũ chuyển `retired`, mô hình mới `active` và dòng audit nằm trong một transaction (cần replica set); index `one_active` chặn hai mô hình cùng active. Quay lui là kích hoạt lại phiên bản `retired`, cùng quy tắc. `lock:model:activate` chỉ tránh làm trùng: Redis tắt vẫn kích hoạt đúng. API có thể còn trả mô hình cũ tối đa 5 phút, khi một request ghi cache đúng lúc đang chuyển hoặc Redis lỗi nên không xóa được `model:active`. Khóa sót lại do Redis lỗi tự hết sau 30 s.
- **Quyền:** mỗi request đọc `perm:{user}` (`effective_mask`, `perm_version`; 15 phút) hoặc MongoDB. Token mang `pv`; lệch với `perm_version` → `401 perm_stale`, nên thu hồi quyền có hiệu lực ngay request kế tiếp. Thiếu bit → 403; bản ghi của đơn vị khác → 404.
- **Rate limit:** `rl:{user}:{route}:{phút}` bằng `INCR` + `EXPIRE`, mặc định 120 request/phút (`RATE_LIMIT_PER_MIN`).
- **Redis chỉ là cache:** lỗi Redis coi như trượt cache, API đọc MongoDB. Sau một lỗi, API bỏ qua Redis ít nhất 5 s (lâu hơn nếu lần lỗi chậm). Đo trên prototype: request đầu tiên sau khi tắt container Redis mất 8 s (chờ tra DNS tên `redis`), các request sau khoảng 7 ms.
- **Khóa phân tán** (`app/locks.py`): `SET NX PX` + `INCR fence` trong một script Lua; nhả và gia hạn đều so token. Tính đúng do MongoDB giữ bằng `fenced_update` (`last_fence`).
- **Token giả lập:** người dùng mô phỏng không có mật khẩu nên không có route đăng nhập; `python -m services.api.mint_token <user_id>` in token.

Test chạy trên bản sao `rop_api_test` (không đụng `rop_ops`) và Redis DB 15. Có test ép khóa hết hạn giữa chừng: tiến trình cũ ghi với fence cũ bị MongoDB từ chối.
