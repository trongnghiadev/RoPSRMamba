# Lambda ingest

S3 `landing/source=<nguồn>/...` → SQS → `handler.lambda_handler` → `objects/bronze/`, `objects/thumbs/` và collection `images` (đề tài §6.1).

- `_id = sha256(bytes gốc)`; nạp lại cùng ảnh không tạo document mới, không đổi `updated_at`. Cùng bytes ở đường dẫn khác được ghi vào `also_seen_at`.
- Định dạng xác định theo magic bytes, không theo đuôi tệp (PNG mang đuôi `.jpg` vẫn thành `.png` ở bronze).
- Xóa metadata không đổi pixel, theo danh sách trắng: JPEG chỉ giữ JFIF, ICC, Adobe và các segment giải mã, bỏ mọi thứ sau EOI; PNG chỉ giữ chunk ảnh và màu; TIFF dựng lại từ pixel, chỉ nhận nén không mất mát và một trang. Thử trên 300 ảnh thật: pixel giống hệt.
- Ghi S3 trước, MongoDB sau. Tệp không phải ảnh, quá 25 MB hoặc hỏng thì bỏ qua và ghi log; lỗi S3/MongoDB trả lại tin cho SQS (partial batch failure).
- Nhãn, ca khám của dữ liệu công khai để trống cho J2 điền (`case_unassigned`, `mapping_version: none`); đơn vị của dữ liệu công khai luôn là `org_<nguồn>`.
- Ảnh tải lên (`source=upload`) phải có metadata `org-id`, có thể có `case-id`, `eye`. API phải ký các header `x-amz-meta-*` này vào presigned URL, nếu không người tải tự đặt được đơn vị. Cùng bytes do đơn vị khác tải lên được ghi vào `also_seen_at` kèm `org_id`, `case_id`.
- Ảnh tải lên được báo lại cho người tải: ingest ghi `done`, hoặc `rejected` kèm lý do (`not_image`, `too_big`, `damaged`, `unsupported`) vào document `uploads` có `_id` là tên tệp. API tạo document này trước; không có thì ingest không tự tạo.
- Ostrava: chỉ nạp `images_stack_without_captions/`; khi đồng bộ lên landing cần giữ đúng đường dẫn như dump để `source_path` khớp.

Hàng đợi, DLQ và hàm nằm trong stack `RopIngest` (`infra/rop_infra/ingest.py`); trên Lambda, URI MongoDB đọc từ SSM `/rop/ingest/mongo_uri`.

## Test

Cần MongoDB của prototype (`docker compose -f docker/compose.yaml up -d mongo`); không có MongoDB thì các test cần nó tự bỏ qua.

```powershell
docker run --rm --network rop_default -v "${PWD}:/work" -w /work -e MONGO_URI="mongodb://mongo:27017/?directConnection=true" python:3.12.8-slim sh -c "pip install -q -r services/ingest/requirements.txt && python -m pytest -q services/ingest/tests"
```
