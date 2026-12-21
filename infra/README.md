# Hạ tầng AWS (CDK)

CDK Python, vùng cố định `ap-southeast-1`. Chạy trong container `infra` của `docker/compose.yaml` (không cài CDK lên máy).

| Stack | Tài nguyên | Tính tiền |
|---|---|---|
| `RopBase` | Bucket `rop-lake-<account>` (chặn truy cập công khai, SSE-S3, chỉ TLS, versioning, lifecycle theo §6.2) và bucket access log (giữ 30 ngày) | Theo dung lượng lưu |
| | Athena workgroup `rop`: tối đa 1 GB quét mỗi truy vấn, kết quả ở `athena-results/` (xóa sau 7 ngày) | Theo byte quét |
| | Budgets `rop-monthly` ($10/tháng; cảnh báo 50/80/100% thực tế, 100% dự báo) và `rop-emr-serverless` ($10/năm, dịch vụ Amazon EMR); cảnh báo gửi SNS `rop-budget-alerts` | |
| | Lambda `rop-auto-stop`: 00:00 giờ Việt Nam dừng mọi EC2 đang chạy có tag `auto-stop=true`; log giữ 14 ngày | Trong hạn mức miễn phí của Lambda |
| | IAM Access Analyzer `rop-account` (truy cập từ ngoài tài khoản) | Không |
| `RopCatalog` | Glue database `bronze`, `silver`, `gold`, `ml`, `ops`, `dq` (dữ liệu ở `warehouse/<db>.db/`) | Trong hạn mức miễn phí của Glue Data Catalog |
| | Role `rop-ingest`, `rop-spark`, `rop-inference`, `rop-api`: mỗi role chỉ đọc/ghi prefix S3, database Glue và tham số SSM `/rop/<thành phần>/` của mình | Không |
| | IAM user `colab-trainer`: đọc `shards/`, ghi `landing/_colab/`; khóa truy cập tạo tay trên console | Không |

Mọi tài nguyên có tag `project=rop-lake`. Không có NAT Gateway, Elastic IP, VPC endpoint hay dịch vụ nào trong §9.4.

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

`alertEmail` chỉ truyền lúc deploy; AWS gửi thư xác nhận và cảnh báo chỉ tới khi đã bấm xác nhận. Mặc định bucket được giữ lại khi `cdk destroy`; muốn xóa cả dữ liệu thì thêm `-c retainData=false` cho cả `deploy` lẫn `destroy`.
