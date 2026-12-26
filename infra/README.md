# Hạ tầng AWS (CDK)

CDK Python, vùng cố định `ap-south-1` (Mumbai): tổ chức quản lý tài khoản AWS chỉ mở vùng này, và chặn EMR Serverless cùng IAM Access Analyzer ở mọi vùng. Chạy trong container `infra` của `docker/compose.yaml` (không cài CDK lên máy).

| Stack | Tài nguyên | Tính tiền |
|---|---|---|
| `RopBase` | Bucket `rop-lake-<account>` (chặn truy cập công khai, SSE-S3, chỉ TLS, versioning, lifecycle theo §6.2) và bucket access log (giữ 30 ngày) | Theo dung lượng lưu |
| | Athena workgroup `rop`: tối đa 1 GB quét mỗi truy vấn, kết quả ở `athena-results/` (xóa sau 7 ngày) | Theo byte quét |
| | Budgets `rop-monthly` ($10/tháng; cảnh báo 50/80/100% thực tế, 100% dự báo) và `rop-glue-jobs` (trần tổng $10 cho Spark trên AWS bằng Glue jobs, một kỳ 12/2026–11/2027 phủ hết dự án); cảnh báo gửi SNS `rop-budget-alerts` | Không (chỉ cảnh báo, không dùng budget action) |
| | Lambda `rop-auto-stop`: 00:00 giờ Việt Nam dừng mọi EC2 đang chạy có tag `auto-stop=true`; log giữ 14 ngày | Trong hạn mức miễn phí của Lambda |
| `RopCatalog` | Glue database `bronze`, `silver`, `gold`, `ml`, `ops`, `dq` (dữ liệu ở `warehouse/<db>.db/`) | Trong hạn mức miễn phí của Glue Data Catalog |
| | Role `rop-ingest`, `rop-spark`, `rop-inference`, `rop-api`: mỗi role chỉ đọc/ghi prefix S3, database Glue và tham số SSM `/rop/<thành phần>/` của mình (bảng dưới) | Không |
| | IAM user `colab-trainer`: đọc `shards/`, ghi `landing/_colab/`; khóa truy cập tạo tay trên console | Không |
| `RopPipeline` (chỉ tạo khi có `-c sparkInstanceId=i-…`) | State machine Step Functions `build_data_version`: bật máy EC2 → raw_files → J1 → J1 Colab → J2 → repair → J3 → J4 → J5 → J6 → J7 → J8 → tắt máy (J3, J4 độc lập nhưng chạy lần lượt vì chung một máy). Mỗi bước chạy `spark/pipeline/step.py` qua SSM Run Command trong image `rop-spark`, hỏi trạng thái 30 s một lần; lỗi thì thử lại một lần (trừ J7), job tự dừng (mã 3) thì không thử lại; bước nào lỗi cũng tắt máy rồi dừng. Execution hết giờ (8 h) hoặc bị dừng tay thì không tự tắt được máy: máy phải có tag `auto-stop=true` để `rop-auto-stop` tắt lúc 00:00. Vì thế cũng không nên bắt đầu chạy sát nửa đêm. Quyền bật/tắt và chạy lệnh chỉ trên đúng máy đó. Log mọi sự kiện (giữ 14 ngày), X-Ray | Theo số lần chuyển trạng thái (4 000 lần miễn phí/tháng). Ước tính: mỗi 30 s chờ thêm 3 lần, với thời gian chạy cục bộ 28 phút là ~250 lần; máy 2 vCPU chạy lâu hơn thì nhiều hơn theo tỉ lệ |
| `RopIngest` | Hàng đợi SQS `rop-ingest` (+ DLQ `rop-ingest-dlq`, giao tối đa 3 lần, giữ 14 ngày), thông báo S3 cho `landing/source=` (bộ lọc viết `landing/source%3D`, vì S3 không khớp dấu `=` viết thẳng) | Trong hạn mức miễn phí của SQS |
| | Lambda `rop-ingest` (mã ở `services/ingest/`, Python 3.12, 1 GB, 60 s, tối đa 5 bản chạy song song để giữ tải lên Atlas M0); dùng role `rop-ingest`; log giữ 14 ngày; cảnh báo khi DLQ có tin, gửi vào `rop-budget-alerts` | Trong hạn mức miễn phí của Lambda |
| `RopInference` | Kho ECR `rop-inference` (tag không ghi đè được; image không tag bị xóa sau 7 ngày, image có tag cũ phải xóa tay) | Theo dung lượng nén, khoảng 0,32 GB mỗi image |
| | Hàng đợi SQS `rop-inference` (+ DLQ, giao tối đa 3 lần, giữ 14 ngày), cảnh báo khi DLQ có tin; role `rop-api` chỉ được gửi tin và đọc số tin của hai hàng đợi | Xem ghi chú request SQS ở dưới |
| | Lambda `rop-inference` (image ở `services/inference/`, 3 GB, 120 s, tối đa 3 bản chạy song song) và lịch mỗi giờ đóng các job kẹt; chỉ tạo khi `cdk.json` có `inferenceImage`. Hàm được gửi thông báo drift vào topic SNS cảnh báo | Trong hạn mức miễn phí của Lambda nếu suy luận trên mẫu |
| `RopServe`, khi `cloudFront` là `true` | CloudFront trước bucket riêng chứa trang web (chỉ CloudFront đọc được); `/api/*` đi tới API Gateway, không lưu đệm. Kèm CSP và các header bảo mật. Không có WAF (tối thiểu khoảng 5 USD/tháng) | Trong hạn mức miễn phí của CloudFront |
| `RopServe`, khi `cloudFront` là `false` (đang dùng) | Lambda `rop-site` (mã ở `services/site/`, 512 MB) chứa sẵn các tệp của trang web, API Gateway gọi nó cho mọi đường dẫn ngoài `/api/`. Không có bucket web và CloudFront; header bảo mật giống nhau | Theo số request, rất nhỏ khi trình diễn |
| | API Gateway HTTP API `rop-api` (20 request/giây, dồn tối đa 40; không có CloudFront thì 50 và 100) và Lambda `rop-api` (mã ở `services/api/`, Python 3.12, 1 GB, 29 s); dùng role `rop-api`; log giữ 14 ngày, không ghi IP hay tên người dùng | Theo số request, rất nhỏ khi trình diễn |
| | Cognito user pool `rop-users`: chỉ quản trị tạo được tài khoản, mật khẩu nhập ở trang của Cognito | Trong hạn mức miễn phí (gói Lite) |

| Role | Đọc | Ghi | Khác |
|---|---|---|---|
| `rop-ingest` | `landing/` | `objects/bronze/`, `objects/thumbs/` | `landing/` bất biến, không ai trong các role được ghi trừ đường upload của API |
| `rop-spark` | `landing/`, `objects/`, `warehouse/`, `code/` (script job), `tmp/` | `warehouse/`, `objects/silver/`, `shards/`, `tmp/` (kèm xóa, cho ghi đè và dọn snapshot Iceberg) | Role của Glue job; ghi mọi database Glue; chỉ Glue của chính tài khoản được dùng; log ở `/aws-glue/` |
| `rop-inference` | `models/`, `objects/bronze/`, `objects/silver/` | `outputs/` | |
| `rop-api` | `outputs/`, `objects/bronze/`, `objects/silver/`, `objects/thumbs/`, `warehouse/gold.db/`, `athena-results/` | `landing/source=upload/`, `athena-results/` | Chỉ đọc database `gold`; chạy truy vấn trong workgroup `rop` |

Glue job dùng role `rop-spark`: script đặt ở `s3://rop-lake-<account>/code/`, `--TempDir s3://rop-lake-<account>/tmp/`, log Spark UI (nếu bật) cũng dưới `tmp/`. Role không có quyền trên bucket `aws-glue-assets-*` mà console tạo mặc định, nên job tạo bằng console phải sửa ba đường dẫn này. Iceberg dùng catalog `glue_catalog` (`--datalake-formats iceberg`); role đọc được database `default` cho trường hợp bật `--enable-glue-datacatalog`, nhưng không ghi được vào đó. Trên Glue, số worker tính cả driver: 2 worker G.1X chỉ có 1 executor.

Không role nào ghi được `models/`: gói mô hình do quản trị viên chép lên bằng tài khoản của mình.

Mọi tài nguyên có tag `project=rop-lake`. Muốn lọc chi phí theo tag này trong Cost Explorer, phải bật nó làm cost allocation tag trong trang Billing (chỉ có hiệu lực với chi phí phát sinh sau khi bật). Không có NAT Gateway, Elastic IP, VPC endpoint hay dịch vụ nào trong §9.4.

## Kiểm tra trên máy

```powershell
docker compose -f docker/compose.yaml build infra
docker compose -f docker/compose.yaml run --rm infra cdk synth --quiet
docker compose -f docker/compose.yaml run --rm infra python3 -m pytest tests -q -p no:cacheprovider
```

Khi `cloudFront` là `false`, synth cần bản build của trang web: chạy `npm --prefix web ci` và `npm --prefix web run build` trước.

`cdk synth` chạy kèm cdk-nag (bộ AwsSolutions): vi phạm chưa ghi lý do sẽ làm synth thất bại. Các ngoại lệ đều có lý do trong mã (`ack(...)`). Test kiểm thêm: quyền chỉ có `*` ở cuối prefix đã định, mỗi role chỉ ghi được prefix của mình, chỉ Spark ghi được Glue, không có khóa truy cập trong template, không có dịch vụ cấm, và một ca đối chứng chứng minh cdk-nag thật sự chặn quyền `*`.

## Deploy

Cần khóa AWS của chủ tài khoản. Dùng khóa tạm của `aws login` (đăng nhập trên trình duyệt, tự hết hạn), đưa vào container qua biến môi trường; không ghi khóa vào tệp nào trong repo. Chạy trong PowerShell từ thư mục gốc repo:

```powershell
aws login --region ap-south-1
aws configure export-credentials --format powershell | Invoke-Expression
$env:CDK_DEFAULT_ACCOUNT = aws sts get-caller-identity --query Account --output text
```

Khóa xuất ra là khóa tĩnh và hết hạn sau ít phút (CLI tự làm mới, container thì không): chạy lại dòng `export-credentials` ngay trước mỗi lệnh dưới đây nếu đã để lâu. Sau đó (lần đầu phải bootstrap một lần cho tài khoản và vùng):

```powershell
docker compose -f docker/compose.yaml run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN -e CDK_DEFAULT_ACCOUNT infra cdk bootstrap
docker compose -f docker/compose.yaml run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN -e CDK_DEFAULT_ACCOUNT infra cdk diff
docker compose -f docker/compose.yaml run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN -e CDK_DEFAULT_ACCOUNT infra cdk deploy --all
```

Thêm `-c alertEmail=<email>` vào lệnh deploy nếu muốn nhận cảnh báo chi phí, DLQ và drift qua thư; AWS gửi thư xác nhận và cảnh báo chỉ tới khi đã bấm xác nhận. Không có email thì cảnh báo vẫn vào topic SNS.

Thêm `-c webOrigin=https://<tên miền>` để trang web ở đúng địa chỉ đó gửi ảnh thẳng lên bucket (CORS, chỉ PUT). Lần deploy sau của `RopBase` thiếu tham số này thì CORS bị gỡ và trang tải ảnh không gửi được.

Hai budget không trừ tín dụng (`IncludeCredit: false`): tài khoản gói Free trả bằng tín dụng, để mặc định thì budget luôn ghi 0 USD và không cảnh báo. Số tín dụng còn lại: `aws freetier get-account-plan-state --region us-east-1`.

Budget `rop-glue-jobs` lọc theo tên dịch vụ `AWS Glue` trong Cost Explorer. Sau lần tính phí Glue đầu tiên, xem `aws ce get-dimension-values --dimension SERVICE` để chắc tên đúng, vì tên sai thì budget âm thầm ghi $0.

Trước khi deploy `RopIngest`:
- Đặt URI Atlas (không chứa mật khẩu, đăng nhập bằng role) vào SSM `/rop/ingest/mongo_uri`, kiểu `String` hoặc `SecureString` với khóa `aws/ssm`, dạng `mongodb+srv://<cluster>/?authMechanism=MONGODB-AWS&authSource=%24external`.
- Trên Atlas: role `rop-ingest` phải là database user kiểu IAM Role, ghi được `images` và `uploads` (thiếu quyền ở `uploads` thì ảnh tải từ trang web vẫn vào `images` nhưng tin bị giao lại rồi rơi vào DLQ); IP access list mở `0.0.0.0/0` vì Lambda không nằm trong VPC (không dùng NAT).

Thông báo S3 chỉ áp dụng cho object mới; ảnh đã có trong `landing/` không tự được nạp. Lambda đọc hàng đợi bằng long polling liên tục (khoảng 650 nghìn request SQS/tháng, dưới hạn mức miễn phí 1 triệu); cộng cả `RopInference` thì tổng khoảng 1,3 triệu, vượt hạn mức (ước tính khoảng 0,12 USD/tháng với giá 0,40 USD mỗi triệu request).

Deploy `RopInference` gồm hai lần, vì hàm cần image có sẵn trong ECR:

1. `cdk deploy RopInference --exclusively`: tạo kho ECR và hàng đợi.
2. Đẩy image lên kho (`docker build --provenance=false …`, cách build ở `services/inference/README.md`), lấy digest của nó.
3. Thêm `"inferenceImage": "sha256:<digest>"` vào `context` trong `infra/cdk.json`, commit, rồi chạy lại lệnh ở bước 1: tạo hàm và lịch. Muốn theo dõi drift thì thêm cả `"driftBaseline": "models/…"` (key của tệp mốc đã chép vào bucket); không có thì hàm không đếm drift và không gửi thông báo nào.

Đừng truyền digest bằng `-c`: lần deploy sau quên tham số thì CDK xóa hàm và lịch, trong khi API vẫn nhận yêu cầu. `--exclusively` để không deploy lại `RopBase`: thiếu `-c alertEmail` thì stack đó mất đăng ký email cảnh báo. Grad-CAM trên Lambda đo một lần: 4,2 giây cho một ảnh DenseNet-121 khi hàm đã khởi động sẵn; lần gọi đầu tiên sau khi deploy mất thêm khoảng 15 giây. Lô 5 tin dự kiến vừa 120 s; chưa thử lô đầy. Trước bước 3 cần có SSM `/rop/inference/mongo_uri` (dạng giống `/rop/ingest/mongo_uri`) và `/rop/redis/url`, và user Atlas của role `rop-inference` ghi được `jobs`, `predictions`, đọc được `models`, `images`.

Đo phát lại (E13, `experiments/README.md`) không ghi vào `rop_ops`: tạm cho hai hàm ghi sang database `rop_replay`, đo xong thì trả lại. Bộ đếm trong Redis vẫn dùng chung, nên trang Phát lại trực tiếp hiện cả ảnh của lần đo, tối đa 2 giờ. Không đo khi đang bật `driftBaseline`.

1. Trên Atlas, thêm quyền `readWrite` trên `rop_replay` cho database user của role `rop-ingest` và `rop-inference`; người chạy đo cần thêm `dbAdmin` để tạo validator.
2. `cdk deploy RopIngest RopInference --exclusively -c mongoDb=rop_replay`.
3. Đo xong, chạy `python -m experiments.e13_replay check --bucket <bucket>` cho tới khi nó báo hàng đợi và DLQ rỗng. Còn tin mà đã trả hàm về thì ảnh phát lại sẽ được nạp vào `rop_ops`. Tin của lần đo nằm trong DLQ thì xem lý do rồi xóa, **không gửi lại**.
4. Chạy lại lệnh ở bước 2 **không có** `-c mongoDb`, rồi chạy `check` lần nữa: cả hai hàm phải ghi vào `rop_ops`.

Trong lúc đo, ảnh tải từ trang web sẽ không vào hệ thống và yêu cầu dự đoán từ trang web bị bỏ qua, nên đừng dùng hai việc này.

Deploy `RopServe` (trang web, API, đăng nhập). Chuẩn bị trước:

- Chọn `"cloudFront"` trong `infra/cdk.json`. Đang là `false` vì AWS từ chối tạo CloudFront cho tới khi tài khoản được xác minh (lỗi 403 "Your account must be verified", phải liên hệ AWS Support). Xác minh xong thì đổi thành `true` và deploy lại. Tên miền sẽ đổi, nên phải làm lại từ bước 2.
- Khi `cloudFront` là `false`, chạy `npm --prefix web run build` trước: bản build nằm trong gói của hàm `rop-site`. Sửa trang web thì build rồi deploy lại `RopServe`.
- `cdk deploy RopCatalog --exclusively` để role `rop-api` đọc được `objects/silver/`, và `RopInference` bước 1 để có hàng đợi.
- SSM `/rop/api/mongo_uri` (dạng giống `/rop/ingest/mongo_uri`), `/rop/redis/url`, và `/rop/api/token_secret`: khóa ký token của API, kiểu `SecureString`, ít nhất 32 ký tự ngẫu nhiên. Thiếu một trong ba thì hàm không khởi động. Đổi khóa thì mọi phiên đang mở phải xin token mới.
- Trên Atlas, user của role `rop-api` có quyền `read` trên cả `rop_ops` (trang quản trị liệt kê collection và dung lượng) và ghi được `jobs`, `audit_logs`, `users`, `organizations`, `models`, `uploads`, `privacy_ledger`, `privacy_releases`.

Rồi:

1. `cdk deploy RopServe --exclusively`. Lệnh in ra `SiteUrl`, `UserPoolId`, và `SiteBucket` nếu có CloudFront.
2. Tạo `infra/cdk.context.json` với nội dung `{"webOrigin": "<SiteUrl>"}`, rồi `cdk deploy RopBase --exclusively`, để trang web gửi được ảnh lên bucket. CDK tự đọc tệp này; tệp không commit vì repo công khai. Máy khác deploy `RopBase` mà thiếu tệp này thì trang web mất quyền gửi ảnh. Nếu email cảnh báo được đăng ký bằng `-c alertEmail` thì phải kèm lại tham số đó, không thì mất đăng ký; đăng ký bằng tay thì không bị ảnh hưởng.
3. Chỉ khi có CloudFront: build và đưa trang web lên. Phải ghi rõ kiểu tệp `.js`, `.css`: AWS CLI trên Windows đoán kiểu theo registry, đoán sai thì trình duyệt không chạy tệp. Đưa `assets/` lên trước, và đừng xóa tệp cũ ngay, vì trang đang mở vẫn cần chúng:

```powershell
npm --prefix web run build
aws s3 sync web/out "s3://<SiteBucket>" --exclude "*" --include "assets/*.js" --content-type text/javascript --cache-control "public,max-age=31536000,immutable"
aws s3 sync web/out "s3://<SiteBucket>" --exclude "*" --include "assets/*.css" --content-type text/css --cache-control "public,max-age=31536000,immutable"
aws s3 sync web/out "s3://<SiteBucket>" --exclude "*" --include "assets/*.woff*" --cache-control "public,max-age=31536000,immutable"
aws s3 sync web/out "s3://<SiteBucket>" --exclude "assets/*" --cache-control no-cache
```

4. Tạo tài khoản: vào console Cognito, pool `rop-users`, tạo người dùng có tên đúng bằng `_id` trong collection `users` (ví dụ `usr_bs_rop_vl`), tự đặt mật khẩu tạm; lần đăng nhập đầu Cognito bắt đổi. Quyền vẫn lấy từ MongoDB: có tài khoản Cognito mà không có trong `users` thì không vào được.
5. Mở `SiteUrl`, đăng nhập thử. Có CloudFront thì xem `POST /api/auth/token` có trả 200 không: CloudFront phải chuyển header `Authorization` tới API Gateway, chỗ này chưa thử được.

Mã băm của đoạn script trong `web/index.html` nằm trong CSP, nên sửa đoạn đó thì phải deploy lại `RopServe` trước khi đưa trang lên. Phiên Cognito dài 8 giờ; token của API vẫn 15 phút, nên thu hồi quyền hay khóa tài khoản ở trang quản trị có hiệu lực ngay. Sửa tay trên Atlas thì người đó còn *xem* được tới 15 phút vì quyền nằm trong Redis; chỉ khóa ở Cognito thì phiên đang mở còn dùng được tới 8 giờ. Tài khoản AWS này chỉ cho 10 hàm Lambda chạy cùng lúc: nạp ảnh giữ tối đa 5, suy luận tối đa 3, nên đừng nạp ảnh hàng loạt trong lúc trình diễn. Hàm để lâu không dùng phải khởi động lại; lần đầu đo trên AWS mất 2,6 giây khởi động, cả lần gọi 4,2 giây. Hàm trả tệp khởi động khoảng 0,1 giây.

`RopPipeline` chưa deploy được: máy EC2 chạy Spark, image trên ECR và mã ở `/opt/rop/` (`repo/`, `spark.env`) là việc tuần 8, và các job J5, J8 còn ghi tệp bằng đường dẫn cục bộ, chưa ghi thẳng lên S3. Kiểm tra trên máy: `cdk synth -c sparkInstanceId=i-0123456789abcdef0 RopPipeline`. Chưa có engine Glue (đề tài chỉ dùng Glue cho E3).

Mặc định bucket được giữ lại khi `cdk destroy`; muốn xóa cả dữ liệu thì thêm `-c retainData=false` cho cả `deploy` lẫn `destroy`. Bucket được giữ lại vẫn chiếm tên `rop-lake-<account>`, nên lần deploy sau sẽ lỗi trùng tên cho tới khi xóa bucket cũ bằng tay.
