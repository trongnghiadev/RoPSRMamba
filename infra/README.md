# Hạ tầng AWS (CDK)

CDK Python, vùng cố định `ap-southeast-1`. Chạy trong container `infra` của `docker/compose.yaml` (không cài CDK lên máy).

| Stack | Tài nguyên | Tính tiền |
|---|---|---|
| `RopBase` | Bucket `rop-lake-<account>` (chặn truy cập công khai, SSE-S3, chỉ TLS, versioning, lifecycle theo §6.2) và bucket access log (giữ 30 ngày) | Theo dung lượng lưu |
| | Athena workgroup `rop`: tối đa 1 GB quét mỗi truy vấn, kết quả ở `athena-results/` (xóa sau 7 ngày) | Theo byte quét |
| | Budgets `rop-monthly` ($10/tháng; cảnh báo 50/80/100% thực tế, 100% dự báo) và `rop-emr-serverless` (trần tổng $10 cho một kỳ 12/2026–11/2027, phủ hết dự án); cảnh báo gửi SNS `rop-budget-alerts` | Không (chỉ cảnh báo, không dùng budget action) |
| | Lambda `rop-auto-stop`: 00:00 giờ Việt Nam dừng mọi EC2 đang chạy có tag `auto-stop=true`; log giữ 14 ngày | Trong hạn mức miễn phí của Lambda |
| | IAM Access Analyzer `rop-account` (truy cập từ ngoài tài khoản) | Không |
| `RopCatalog` | Glue database `bronze`, `silver`, `gold`, `ml`, `ops`, `dq` (dữ liệu ở `warehouse/<db>.db/`) | Trong hạn mức miễn phí của Glue Data Catalog |
| | Role `rop-ingest`, `rop-spark`, `rop-inference`, `rop-api`: mỗi role chỉ đọc/ghi prefix S3, database Glue và tham số SSM `/rop/<thành phần>/` của mình (bảng dưới) | Không |
| | IAM user `colab-trainer`: đọc `shards/`, ghi `landing/_colab/`; khóa truy cập tạo tay trên console | Không |

| Role | Đọc | Ghi | Khác |
|---|---|---|---|
| `rop-ingest` | `landing/` | `objects/bronze/`, `objects/thumbs/` | `landing/` bất biến, không ai trong các role được ghi trừ đường upload của API |
| `rop-spark` | `landing/`, `objects/`, `warehouse/` | `warehouse/`, `objects/silver/`, `shards/` (kèm xóa, cho ghi đè và dọn snapshot Iceberg) | Ghi mọi database Glue; tin cậy EMR Serverless của chính tài khoản |
| `rop-inference` | `models/`, `objects/bronze/`, `objects/silver/` | `outputs/` | |
| `rop-api` | `outputs/`, `objects/bronze/`, `objects/thumbs/`, `warehouse/gold.db/`, `athena-results/` | `landing/source=upload/`, `athena-results/` | Chỉ đọc database `gold`; chạy truy vấn trong workgroup `rop` |

Chưa có role nào ghi `models/`: mô hình được đưa lên khi làm phần huấn luyện.

Mọi tài nguyên có tag `project=rop-lake`. Muốn lọc chi phí theo tag này trong Cost Explorer, phải bật nó làm cost allocation tag trong trang Billing (chỉ có hiệu lực với chi phí phát sinh sau khi bật). Không có NAT Gateway, Elastic IP, VPC endpoint hay dịch vụ nào trong §9.4.

## Kiểm tra trên máy

```powershell
docker compose -f docker/compose.yaml build infra
docker compose -f docker/compose.yaml run --rm infra cdk synth --quiet
docker compose -f docker/compose.yaml run --rm infra python3 -m pytest tests -q -p no:cacheprovider
```

`cdk synth` chạy kèm cdk-nag (bộ AwsSolutions): vi phạm chưa ghi lý do sẽ làm synth thất bại. Các ngoại lệ đều có lý do trong mã (`ack(...)`). Test kiểm thêm: quyền chỉ có `*` ở cuối prefix đã định, mỗi role chỉ ghi được prefix của mình, chỉ Spark ghi được Glue, không có khóa truy cập trong template, không có dịch vụ cấm, và một ca đối chứng chứng minh cdk-nag thật sự chặn quyền `*`.

## Deploy

Cần khóa AWS của chủ tài khoản (biến môi trường `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` truyền vào container; không ghi vào tệp nào trong repo). Lần đầu phải bootstrap một lần cho tài khoản và vùng.

```powershell
docker compose -f docker/compose.yaml run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN infra cdk bootstrap aws://<account>/ap-southeast-1
docker compose -f docker/compose.yaml run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN infra cdk diff
docker compose -f docker/compose.yaml run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN infra cdk deploy --all -c alertEmail=<email nhận cảnh báo>
```

Trước lần deploy đầu, kiểm tra vùng chưa có analyzer loại tài khoản nào tạo từ console (`aws accessanalyzer list-analyzers --region ap-southeast-1`); có rồi thì xóa nó hoặc bỏ analyzer khỏi stack. Budget EMR lọc theo tên dịch vụ trong Cost Explorer (`Amazon Elastic MapReduce`, kèm `Amazon EMR` để chắc ăn). Sau lần tính phí EMR đầu tiên, xem `aws ce get-dimension-values --dimension SERVICE` để chắc tên đúng, vì tên sai thì budget âm thầm ghi $0.

`alertEmail` chỉ truyền lúc deploy; AWS gửi thư xác nhận và cảnh báo chỉ tới khi đã bấm xác nhận. Mặc định bucket được giữ lại khi `cdk destroy`; muốn xóa cả dữ liệu thì thêm `-c retainData=false` cho cả `deploy` lẫn `destroy`. Bucket được giữ lại vẫn chiếm tên `rop-lake-<account>`, nên lần deploy sau sẽ lỗi trùng tên cho tới khi xóa bucket cũ bằng tay.
