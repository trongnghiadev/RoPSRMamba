# Lambda suy luận

Image Lambda (ONNX Runtime CPU) cho luồng dự đoán (đề tài §6.8). Kết quả nghiên cứu, không dùng để chẩn đoán.

## Luồng dự đoán

`POST /predict` (services/api) tạo `jobs`, gửi mỗi ảnh một tin `{job_id, image_id, model_version}` → `worker.py` suy luận, ghi `predictions`, cập nhật `jobs`.

- **Giao trùng không sao:** `predictions` upsert theo (`image_id`, `model_version`), đã có dự đoán của đúng tệp mô hình thì dùng lại. `jobs.results` có mỗi ảnh một phần tử; tiến độ và trạng thái tính lại từ đó trong cùng một lệnh. Lỗi đến muộn không ghi đè kết quả đã có.
- **Lỗi dữ liệu** (ảnh hỏng, ảnh cách ly, mô hình không phục vụ được) ghi vào job, không thử lại. Job có ảnh lỗi thì `failed`, dự đoán của các ảnh khác vẫn dùng được.
- **Lỗi hệ thống** trả tin lại cho hàng đợi. Lần giao thứ ba ghi thêm `internal_error` vào job, tin vẫn vào DLQ; chạy lại từ DLQ thì job được sửa. Nếu lần cuối hàm bị giết vì hết giờ thì không kịp ghi, job đứng ở `running` hoặc `queued`. API chết giữa lúc tạo job và gửi hàng đợi cũng để lại job `queued`.
- **Quét job kẹt:** gọi hàm với `{"task": "sweep"}` (mỗi giờ, lịch ở stack `RopInference`). Job không đổi quá 60 phút thì các ảnh chưa có kết quả được ghi `timed_out` (hoặc lý do cụ thể hơn, như `image_not_available`); ảnh đã có dự đoán vẫn tính là xong. Mỗi lần tối đa 30 job, bỏ qua job giả lập. Tin đến muộn vẫn sửa được job. 60 phút phải dài hơn ba lần visibility timeout của hàng đợi; hàng đợi ùn lâu hơn thế thì job còn sống bị báo `failed` cho tới khi tin được xử lý.
- **Chỉ mô hình đơn đã đăng ký.** `probs.ensemble` là xác suất đem phục vụ, với mô hình đơn thì bằng xác suất của nó. Ngưỡng 0,5 và `calibrated: false` là tạm, chốt sau khi đo test.
- **Truy ngược:** mỗi dự đoán giữ `onnx_sha256`, `data_version`, `preprocess_version`, `silver_sha256`.
- `low_confidence` bật khi có cờ chất lượng ảnh (`too_dark`, `fov_not_found`) hoặc cờ `drift`.

## Drift trực tuyến

`drift.py` đếm độ sáng, độ nét, độ phân giải của ảnh gốc vào histogram theo đơn vị trong Redis. Đủ 100 ảnh thì tính PSI so với ảnh huấn luyện của chính đơn vị đó; một đặc trưng vượt ngưỡng ở hai cửa sổ liền nhau thì báo. Trong lúc báo, dự đoán mới của đơn vị có cờ `drift`.

- Cả bước đếm, đóng cửa sổ và tính PSI là một script Lua, nên các hàm chạy song song không đếm sót. Mỗi ảnh chỉ đếm một lần trong 7 ngày, kể cả khi tin giao lại hay chạy bằng mô hình khác.
- Mốc và ngưỡng: `python3 -m experiments.e14_online_drift export` (sau `experiments.e14_by_date prepare`) ghi `work/e14/baseline.json`; chép vào bucket dưới `models/` (role của hàm đọc được chỗ này) rồi đặt `DRIFT_BASELINE` là key của tệp (trên AWS: `driftBaseline` trong `infra/cdk.json`). Không đặt thì tắt. Hiện chỉ Ostrava và ROP-VL có mốc; Shenzhen, HVDROPDB và FARFUM không được theo dõi.
- **Mốc phải đúng máy đang chụp.** Mốc Ostrava là RetCam 3 (kịch bản E14); ảnh từ hai máy kia của Ostrava sẽ bị báo. Mốc gộp cả ba máy thì ngược lại: luồng chỉ một máy bị báo ở mọi lần phát lại thử. Đơn vị đổi máy có chủ ý thì xuất mốc mới.
- **Mốc ROP-VL là 300 ảnh huấn luyện gần nhất (9/2022–10/2023), chỉ theo dõi độ sáng và độ nét.** Đơn vị này đổi cách cắt ảnh trong năm 2014 và cỡ ảnh còn dao động tiếp, nên mốc trộn mọi năm hoặc có cỡ ảnh thì báo nhầm nhiều. Đổi lại, chỉ đổi cỡ ảnh mà độ sáng, độ nét không đổi thì không được báo; ảnh cũ hơn mốc nhiều (trước 2015, có khi cả 2019–2020) bị báo. Cách chụp đổi thì xuất lại mốc. Số đo ở `experiments/README.md`.
- Chạy lại ảnh cũ sau 7 ngày bị tính như ảnh mới đến, và ảnh chạy trong lúc đang báo cũng mang cờ.
- Redis lỗi, mốc hỏng hoặc đơn vị chưa có mốc thì dự đoán vẫn chạy, không có cờ. Không có cờ vì vậy không có nghĩa là không có drift.
- Mỗi cửa sổ đóng xong lưu một dòng trong Redis (60 cửa sổ gần nhất, hết hạn sau 30 ngày không có ảnh), đọc qua `GET /orgs/{org}/drift` và trang Drift. Mốc mới thì lịch sử bắt đầu lại; trong lúc hai phiên bản hàm chạy xen nhau, trang có thể nhảy qua lại giữa hai mốc.
- Đổi trạng thái báo thì ghi log `{"drift": "alert" | "clear", …}`. Có `ALERT_TOPIC_ARN` thì gửi thêm một thông báo SNS (đơn vị, đặc trưng, PSI, ngưỡng; không có mã ảnh hay thông tin bệnh nhân). Gửi lỗi thì ghi log, và ảnh đến sau 5 phút sẽ gửi lại; đơn vị không gửi ảnh nữa thì thông báo đó không đi. Có thể có thông báo trùng, hoặc thông báo kết thúc của một lần báo chưa từng tới. Đổi mốc khi đang báo, 30 ngày không có ảnh, hoặc Redis mất dữ liệu thì trạng thái bắt đầu lại, nên không có thông báo kết thúc. `ropctl replay` không gửi SNS. Dự đoán ghi trước lúc báo không được gắn cờ lại. `drift_score` vẫn để trống vì PSI là số của cả cửa sổ, không phải của một ảnh.
- Không theo dõi độ tin cậy dự đoán: đã đo, nó không bắt thêm được lỗi ảnh nào đáng kể. Thông báo drift có thể đến từ việc nhóm bệnh nhân đổi, không phải máy chụp hỏng. Ảnh mất màu thì hiện không số đo nào phát hiện được. Tỉ lệ báo nhầm và độ trễ phát hiện: phần E14 trong `experiments/README.md`.

## Bộ đếm trực tiếp

`live.py` đếm theo đơn vị và phút trong Redis: ảnh đã gửi, xong, lỗi, dự đoán ROP, có cờ, độ trễ từ lúc tạo job, GB-giây. Đọc qua `GET /orgs/{org}/live`.

- Mỗi kết quả đếm một lần: tin giao lại sau khi ảnh đã xong, hoặc đã lỗi mà vẫn lỗi, không đếm nữa. Job lỗi rồi được sửa (chạy lại từ DLQ) thì đếm cả lần lỗi lẫn lần xong.
- `waiting` là ước tính: ảnh đã gửi trừ ảnh có kết quả trong một giờ gần nhất. Độ trễ p50, p95 là cận trên của ô (0,5 đến 600 giây).
- `cost_usd_estimate` tính từ thời gian xử lý và bộ nhớ, chưa trừ hạn mức miễn phí, chưa gồm phí request và thời gian khởi động.
- Chưa đếm ảnh mới tải lên, vì Lambda ingest không nối Redis.
- Redis lỗi thì mất số đếm, dự đoán không bị ảnh hưởng. Key tự hết hạn sau hai giờ.

## Grad-CAM

`POST /images/{id}/gradcam` gửi tin có thêm `task: "gradcam"`; kết quả là ảnh WebP ở `outputs/{job_id}/{image_id}/gradcam.webp`, xem qua `GET /images/{id}/gradcam`.

- Tính từ đúng tệp ONNX đã tạo ra dự đoán, không xuất lại: lấy bản đồ đặc trưng ngay trước bước gộp cuối, trọng số kênh là đạo hàm của phần đầu ra tính bằng sai phân (`gradcam.py`).
- Bản đồ luôn là vùng đẩy điểm về phía **có ROP**, kể cả khi dự đoán là không.
- **Khác Grad-CAM thường dùng:** độ đậm nhân với `share`, phần đẩy lên trong tổng các đóng góp lên và xuống. Cách thường dùng chia mỗi bản đồ cho giá trị lớn nhất của chính nó, nên ảnh chắc chắn không ROP vẫn hiện vùng màu đậm.
- Màu đi một chiều từ xanh đậm tới lục lam sáng, thay cho thang cầu vồng. Không dùng Inferno hay Viridis: đáy mắt vốn cam vàng nên vùng nóng lẫn vào nền, nhất là với người mù màu đỏ hoặc xanh lá (bảng dưới).
- Xác suất và ảnh tiền xử lý phải khớp dự đoán đã lưu, nếu không job báo `prediction_mismatch`.
- Độ phân giải gốc chỉ 16×16 ô, vùng màu là gần đúng. Có lúc bản đồ lan ra ngoài đáy mắt. Chỉ để tham khảo, **không phải vị trí tổn thương**.

So với autograd của PyTorch trên 16 ảnh val (`compare_gradcam`, cần torch và timm), bản đồ đã chuẩn hóa về 0–1:

| Mô hình | Lệch tối đa | `share` khi xác suất < 0,5, trung vị (khoảng) | `share` khi ≥ 0,5 | Nhiệt ngoài đáy mắt, trung vị (tối đa) |
|---|---|---|---|---|
| DenseNet-121 | 3,0e-5 | 0,13 (0,02–0,24) | 0,93 (0,64–0,99) | 7 % (33 %) |
| EfficientNet-B0 | 9,6e-5 | 0,09 (0,01–0,32) | 0,85 (0,77–0,93) | 2 % (23 %) |
| Xception | 1,0e-4 | 0,07 (0,00–0,48) | 0,99 (0,88–1,00) | 5 % (88 %) |
| MobileNetV3-Large | 3,8e-3 | 0,17 (0,10–0,28) | 0,80 (0,56–0,87) | 6 % (22 %) |

MobileNetV3 lệch nhiều hơn vì đầu ra không tuyến tính, sai phân chỉ là xấp xỉ. Bản đồ gần rỗng thì lệch tương đối lớn hơn: thử rộng ra 60 ảnh val, Xception lệch tới 6,1e-3 ở một ảnh có `share` gần 0, không nhìn thấy trên ảnh phủ màu.

Vùng nóng khác màu ảnh gốc bao nhiêu, đo trên bản đồ của DenseNet-121 ở 10 ảnh từ bốn nguồn có `share` từ 0,7. "Khác biệt" là khoảng cách OKLab nhân 100, trung vị ở 5 % điểm nóng nhất. "Tương quan" là tương quan hạng giữa độ nóng và khoảng cách đó trong từng ảnh, chỉ tính điểm trong đáy mắt có nhiệt trên 0,1; ghi trung vị (thấp nhất). Mù màu là mô phỏng của Machado và cộng sự (2009). Mẫu nhỏ, chỉ đủ để chọn màu:

| Thang màu, phủ 60 % | Khác biệt: thường / mù đỏ / mù xanh lá | Tương quan: thường / mù đỏ / mù xanh lá |
|---|---|---|
| Cầu vồng (JET) | 12,0 / 11,0 / 9,2 | 0,90 (0,75) / 0,77 (0,37) / 0,74 (0,25) |
| Inferno | 7,6 / 7,0 / 6,4 | 0,89 (0,70) / 0,60 (0,25) / 0,48 (0,18) |
| Viridis | 8,6 / 5,9 / 4,2 | 0,89 (0,82) / 0,64 (0,30) / 0,68 (0,27) |
| **Đang dùng** | 9,6 / 7,3 / 8,4 | 0,96 (0,83) / 0,95 (0,77) / 0,94 (0,70) |

Thang cầu vồng nổi hơn, nhưng khi mù màu thì độ nổi đi theo độ nóng kém hơn, có ảnh chỉ 0,25. Chưa thử với người đọc.

Bản đồ đã lưu không tự tô lại. Đổi thang màu thì phải bỏ `gradcam_key` của các dự đoán đã có bản đồ để tính lại.

## Gọi trực tiếp

Một ảnh `objects/bronze/` và danh sách mô hình → logit và xác suất của từng mô hình:

```json
{"image_key": "objects/bronze/<sha256>.jpg", "models": [{"id": "densenet121.ra_in1k:d057bbc6ed34", "onnx_sha256": "…"}]}
```

- Tiền xử lý là chính tệp `spark/preprocess/transform.py` của J5, chép vào image cùng bản OpenCV. `silver_sha256` trong kết quả so được với `silver.image_preprocess`.
- Bên gọi chỉ rõ mô hình và `onnx_sha256`, lấy từ document `models` trên MongoDB. Gói trong `models/<tên>/<phiên bản>/` khác SHA256 đó, hoặc cần phiên bản tiền xử lý khác, thì bị từ chối.
- Tệp ONNX lưu ở `/tmp`, session giữ trong bộ nhớ giữa các lần gọi. Mô hình không còn trong yêu cầu và tệp tải dở bị bỏ trước khi nạp bộ mới.
- Xác suất **chưa hiệu chỉnh, chưa kết hợp**.
- ONNX Runtime mặc định gửi telemetry về Microsoft; image tắt bằng `ORT_DISABLE_TELEMETRY=1`.
- Ảnh hỏng trả về `error`. Yêu cầu sai, lỗi S3 hoặc mô hình không khớp thì ném lỗi.

Hàng đợi, DLQ, hàm và lịch quét nằm trong stack `RopInference` (`infra/rop_infra/inference.py`). Digest của image đang dùng ghi ở `inferenceImage` trong `infra/cdk.json`. User Atlas của role suy luận cần ghi `jobs`, `predictions` và đọc `models`, `images`.

Biến môi trường: `BUCKET`, `MONGO_URI_PARAM`, `REDIS_URL_PARAM` (tên tham số SSM) trên AWS; `DRIFT_BASELINE` nếu bật drift, `ALERT_TOPIC_ARN` nếu gửi thông báo drift; `LAKE_DIR` (thư mục cùng bố cục với bucket), `MONGO_URI`, `REDIS_URL` khi chạy trên máy; `MONGO_DB` mặc định `rop_ops`.

## Chạy thử

Từ gốc repo. Môi trường Python cần các gói trong `requirements.txt` và `services/api/requirements.txt`, thêm `pillow`. Test của `worker.py` cần MongoDB, của `drift.py` cần Redis; không có thì tự bỏ qua.

```powershell
docker build -f services/inference/Dockerfile -t rop-inference:0.1 .
python -m pytest -q services/inference/tests
python -m services.inference.try_container tiny
python -m services.inference.try_container real work/lake
python -m services.inference.try_flow work/lake
python -m services.inference.compare_gradcam work/lake work/gradcam_check
```

`try_container` giới hạn container gần giống Lambda: 3 GB RAM, 2 CPU, chỉ `/tmp` (512 MB) ghi được, không phải root. `tiny` dùng ảnh tổng hợp và mô hình tí hon. `real` cần dữ liệu và bốn mô hình đã đăng ký trên máy. `try_flow` chạy cả luồng với MongoDB, Redis của prototype, trên database riêng; hàng đợi là bản giả trong bộ nhớ, giao tin theo dạng sự kiện của SQS.

## Kết quả trên máy cá nhân (23/12/2026)

32 ảnh val rải đều nguồn × nhãn, bốn mô hình FP32:

- ảnh sau tiền xử lý trùng từng byte với J5: 32/32;
- logit trùng với kết quả đo ONNX trên val (`val_onnx.csv`) ở cả bốn mô hình; tiêu chí là xác suất lệch dưới 1e-4;
- qua bốn lần chạy: lần gọi đầu 4,0–7,8 s, các lần sau trung vị 1,2–1,5 s mỗi ảnh; bộ nhớ đỉnh 0,99–1,04 GB, gồm cả `/tmp`.

Cả luồng với DenseNet-121 trên 10 ảnh val: job xong, dự đoán đọc qua API trùng kết quả đo ONNX, giao lại toàn bộ tin không đổi gì.

Độ trễ chỉ để tham khảo: mô hình đọc từ đĩa cục bộ, không qua S3, và CPU khác Lambda.
