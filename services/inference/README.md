# Lambda suy luận

Image Lambda (ONNX Runtime CPU): một ảnh `objects/bronze/` và danh sách mô hình → logit và xác suất của từng mô hình (đề tài §6.8). Kết quả nghiên cứu, không dùng để chẩn đoán.

```json
{"image_key": "objects/bronze/<sha256>.jpg", "models": [{"id": "densenet121.ra_in1k:d057bbc6ed34", "onnx_sha256": "…"}]}
```

- Tiền xử lý là chính tệp `spark/preprocess/transform.py` của J5, chép vào image cùng bản OpenCV. `silver_sha256` trong kết quả so được với `silver.image_preprocess`.
- Bên gọi chỉ rõ mô hình và `onnx_sha256`, lấy từ document `models` trên MongoDB. Gói trong `models/<tên>/<phiên bản>/` khác SHA256 đó, hoặc cần phiên bản tiền xử lý khác, thì bị từ chối.
- Tệp ONNX lưu ở `/tmp`, session giữ trong bộ nhớ giữa các lần gọi. Mô hình không còn trong yêu cầu và tệp tải dở bị bỏ trước khi nạp bộ mới.
- Xác suất **chưa hiệu chỉnh, chưa kết hợp**: cách phục vụ (một mô hình hay cả bốn) chốt sau khi đo test.
- ONNX Runtime mặc định gửi telemetry về Microsoft; image tắt bằng `ORT_DISABLE_TELEMETRY=1`.
- Ảnh hỏng trả về `error`. Yêu cầu sai, lỗi S3 hoặc mô hình không khớp thì ném lỗi.

Chưa có: hàng đợi SQS, ghi `predictions`, SNS, Grad-CAM, cờ độ tin cậy thấp, đẩy image lên ECR và stack CDK.

Biến môi trường: `BUCKET` trên AWS; `LAKE_DIR` khi chạy trên máy (thư mục cùng bố cục với bucket).

## Chạy thử

Từ gốc repo. Môi trường Python cần các gói trong `requirements.txt`, thêm `pytest`, `onnx`, `pillow`.

```powershell
docker build -f services/inference/Dockerfile -t rop-inference:0.1 .
python -m pytest -q services/inference/tests
python -m services.inference.try_container tiny
python -m services.inference.try_container real work/lake
```

`try_container` giới hạn container gần giống Lambda: 3 GB RAM, 2 CPU, chỉ `/tmp` (512 MB) ghi được, không phải root. `tiny` dùng ảnh tổng hợp và mô hình tí hon. `real` cần dữ liệu và bốn mô hình đã đăng ký trên máy.

## Kết quả trên máy cá nhân (23/12/2026)

32 ảnh val rải đều nguồn × nhãn, bốn mô hình FP32:

- ảnh sau tiền xử lý trùng từng byte với J5: 32/32;
- logit trùng với kết quả đo ONNX trên val (`val_onnx.csv`) ở cả bốn mô hình; tiêu chí là xác suất lệch dưới 1e-4;
- qua bốn lần chạy: lần gọi đầu 4,0–7,8 s, các lần sau trung vị 1,2–1,5 s mỗi ảnh; bộ nhớ đỉnh 0,99–1,04 GB, gồm cả `/tmp`.

Độ trễ chỉ để tham khảo: mô hình đọc từ đĩa cục bộ, không qua S3, và CPU khác Lambda.
