# Lambda suy luận

Image Lambda (ONNX Runtime CPU) cho luồng dự đoán (đề tài §6.8). Kết quả nghiên cứu, không dùng để chẩn đoán.

## Luồng dự đoán

`POST /predict` (services/api) tạo `jobs`, gửi mỗi ảnh một tin `{job_id, image_id, model_version}` → `worker.py` suy luận, ghi `predictions`, cập nhật `jobs`.

- **Giao trùng không sao:** `predictions` upsert theo (`image_id`, `model_version`), đã có dự đoán của đúng tệp mô hình thì dùng lại. `jobs.results` có mỗi ảnh một phần tử; tiến độ và trạng thái tính lại từ đó trong cùng một lệnh. Lỗi đến muộn không ghi đè kết quả đã có.
- **Lỗi dữ liệu** (ảnh hỏng, ảnh cách ly, mô hình không phục vụ được) ghi vào job, không thử lại. Job có ảnh lỗi thì `failed`, dự đoán của các ảnh khác vẫn dùng được.
- **Lỗi hệ thống** trả tin lại cho hàng đợi. Lần giao thứ ba ghi thêm `internal_error` vào job, tin vẫn vào DLQ; chạy lại từ DLQ thì job được sửa. Nếu lần cuối hàm bị giết vì hết giờ thì không kịp ghi, job đứng ở `running` hoặc `queued`. API chết giữa lúc tạo job và gửi hàng đợi cũng để lại job `queued`; chưa có bước quét các job này.
- **Chỉ mô hình đơn đã đăng ký.** `probs.ensemble` là xác suất đem phục vụ, với mô hình đơn thì bằng xác suất của nó. Ngưỡng 0,5 và `calibrated: false` là tạm, chốt sau khi đo test.
- **Truy ngược:** mỗi dự đoán giữ `onnx_sha256`, `data_version`, `preprocess_version`, `silver_sha256`.
- `low_confidence` hiện chỉ dựa trên cờ chất lượng ảnh (`too_dark`, `fov_not_found`), chưa có drift.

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

Chưa có: SNS, Grad-CAM, đẩy image lên ECR, stack CDK (hàng đợi với `maxReceiveCount` 3 và `ReportBatchItemFailures`). Khi deploy, user Atlas của role suy luận cần thêm quyền đọc `images`, role API cần `sqs:SendMessage`.

Biến môi trường: `BUCKET`, `MONGO_URI_PARAM`, `REDIS_URL_PARAM` (tên tham số SSM) trên AWS; `LAKE_DIR` (thư mục cùng bố cục với bucket), `MONGO_URI`, `REDIS_URL` khi chạy trên máy; `MONGO_DB` mặc định `rop_ops`.

## Chạy thử

Từ gốc repo. Môi trường Python cần các gói trong `requirements.txt` và `services/api/requirements.txt`, thêm `onnx`, `pillow`. Test của `worker.py` cần MongoDB, không có thì tự bỏ qua.

```powershell
docker build -f services/inference/Dockerfile -t rop-inference:0.1 .
python -m pytest -q services/inference/tests
python -m services.inference.try_container tiny
python -m services.inference.try_container real work/lake
python -m services.inference.try_flow work/lake
```

`try_container` giới hạn container gần giống Lambda: 3 GB RAM, 2 CPU, chỉ `/tmp` (512 MB) ghi được, không phải root. `tiny` dùng ảnh tổng hợp và mô hình tí hon. `real` cần dữ liệu và bốn mô hình đã đăng ký trên máy. `try_flow` chạy cả luồng với MongoDB, Redis của prototype, trên database riêng; hàng đợi là bản giả trong bộ nhớ, giao tin theo dạng sự kiện của SQS.

## Kết quả trên máy cá nhân (23/12/2026)

32 ảnh val rải đều nguồn × nhãn, bốn mô hình FP32:

- ảnh sau tiền xử lý trùng từng byte với J5: 32/32;
- logit trùng với kết quả đo ONNX trên val (`val_onnx.csv`) ở cả bốn mô hình; tiêu chí là xác suất lệch dưới 1e-4;
- qua bốn lần chạy: lần gọi đầu 4,0–7,8 s, các lần sau trung vị 1,2–1,5 s mỗi ảnh; bộ nhớ đỉnh 0,99–1,04 GB, gồm cả `/tmp`.

Cả luồng với DenseNet-121 trên 10 ảnh val: job xong, dự đoán đọc qua API trùng kết quả đo ONNX, giao lại toàn bộ tin không đổi gì.

Độ trễ chỉ để tham khảo: mô hình đọc từ đĩa cục bộ, không qua S3, và CPU khác Lambda.
