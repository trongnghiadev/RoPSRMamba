# Lambda ingest

S3 `landing/source=<nguồn>/...` → SQS → `handler.lambda_handler` → `objects/bronze/`, `objects/thumbs/` và collection `images` (đề tài §6.1).

- `_id = sha256(bytes gốc)`; nạp lại cùng ảnh không tạo document mới, không đổi `updated_at`. Cùng bytes ở đường dẫn khác được ghi vào `also_seen_at`.
- Định dạng xác định theo magic bytes, không theo đuôi tệp (PNG mang đuôi `.jpg` vẫn thành `.png` ở bronze).
- Xóa metadata không mã hóa lại pixel: JPEG bỏ APP1/APP13/COM, PNG bỏ chunk văn bản/EXIF/thời gian, TIFF lưu lại không nén mất mát.
- Ghi S3 trước, MongoDB sau. Tệp không phải ảnh, quá 25 MB hoặc hỏng thì bỏ qua và ghi log; lỗi S3/MongoDB trả lại tin cho SQS (partial batch failure).
- Nhãn, ca khám của dữ liệu công khai để trống cho J2 điền. Ảnh tải lên (`source=upload`) phải có metadata `org-id`, có thể có `case-id`, `eye`.

Hàng đợi, DLQ và hàm Lambda chưa có trong CDK.

## Test

Cần MongoDB của prototype (`docker compose -f docker/compose.yaml up -d mongo`); không có MongoDB thì các test cần nó tự bỏ qua.

```powershell
docker run --rm --network rop_default -v "${PWD}:/work" -w /work -e MONGO_URI="mongodb://mongo:27017/?directConnection=true" python:3.12.8-slim sh -c "pip install -q -r services/ingest/requirements.txt && python -m pytest -q services/ingest/tests"
```
