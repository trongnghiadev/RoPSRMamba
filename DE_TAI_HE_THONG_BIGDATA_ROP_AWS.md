# ĐỀ TÀI

## Xây dựng hệ thống Lakehouse dữ liệu lớn trên AWS cho ảnh đáy mắt bệnh võng mạc trẻ sinh non (ROP): thu nhận, xử lý phân tán, phiên bản hóa dữ liệu và phục vụ mô hình phân loại

**Tên tiếng Anh:** A Serverless Lakehouse on AWS for Multi-Source Retinopathy of Prematurity Fundus Images: Ingestion, Distributed Processing, Data Versioning and Model Serving

**Phiên bản 2.8 — 26/12/2026** (v2.8: §7.4 thay bằng số đo thật của E1–E19, trừ E9 và E13 chưa đo, kèm danh sách phần còn thiếu; v2.7: MongoDB Atlas xác thực bằng AWS IAM thay cho mật khẩu, mỗi IAM role của thành phần là một database user; v2.6: thêm thí nghiệm E19 so sánh có/không pipeline về độ đúng và thời gian truy vấn, bộ đáp án chuẩn `ref.query_answers`, RQ11; v2.5: thêm khóa phân tán bằng Redis có fencing token §6.14.1 và thí nghiệm E18; v2.4: thêm 5 tính năng mở rộng §6.15 — phát lại lượt khám thời gian thực và drift trực tuyến, thẻ sức khỏe bộ dữ liệu, thống kê chung có bảo vệ riêng tư, tìm ca tương tự, dòng thời gian bệnh nhân; v2.3: thêm cache Redis — Upstash serverless §6.14; v2.2: bổ sung truy vấn MongoDB bằng PySpark §6.11, prototype và sửa dữ liệu §6.12, thống kê bằng R §6.13, so sánh với phương án khác §7.3, thực nghiệm và kết quả §7.4; v2.1: kho vận hành chuyển từ DynamoDB sang MongoDB Atlas M0, đồng bộ sang lakehouse bằng MongoDB Spark Connector) · Trạng thái: đề xuất · Thay thế v1.0 (v1.0 bám theo kiến trúc tham chiếu SageMaker; v2.x thiết kế lại từ yêu cầu) · Liên quan: `DE_XUAT_HE_THONG_WEBSITE.md`, `DE_CUONG_NGHIEN_CUU_RoP_SR_Mamba_V4.1.md`

> **Định hướng.** Trọng tâm là **kỹ thuật hệ thống dữ liệu lớn**: lakehouse trên S3 với bảng **Apache Iceberg**, xử lý phân tán bằng **Apache Spark** (một nút EC2 cho phát triển, **AWS Glue jobs** cho thí nghiệm mở rộng), điều phối bằng **Step Functions**, kiểm soát chất lượng và phiên bản dữ liệu, phục vụ mô hình **serverless**. Phần học sâu là một **khách hàng của lakehouse**: dùng các CNN có sẵn và ensemble, huấn luyện trên **Google Colab Pro (GPU T4)**.
>
> **Dữ liệu:** chỉ dùng bộ dữ liệu công khai đã khử định danh. Kết quả phân loại là sản phẩm học thuật, không dùng cho chẩn đoán.

---

## 1. Lý do chọn đề tài

1. **Dữ liệu ROP công khai phân tán và không đồng nhất:** khác thiết bị, độ phân giải, định dạng, quy ước nhãn (giai đoạn 0–5, plus/pre-plus, nhị phân), cấu trúc thư mục; có thể trùng ảnh giữa các bộ. Ví dụ từ khảo sát (`KHAO_SAT_BO_DU_LIEU_ROP.md`, đã tải và kiểm tra cả 5 bộ): Ostrava (Séc, 6.004 ảnh, 13 mã chẩn đoán, 3 máy, có ID bệnh nhân), Shenzhen (TQ, 1.099 ảnh, 5 lớp, có ID bệnh nhân), ROP-VL (TQ, 2.020 ảnh, 8 lớp gồm GĐ4–5), FARFUM-RoP (Iran, 1.533 ảnh, chỉ nhãn plus), HVDROPDB (Ấn Độ, ROP/Normal + mask phân đoạn) — ít nhất 6 loại camera, 4 quốc gia, 5 quy ước nhãn, license từ CC0 (kèm ghi chú phi thương mại) đến CC BY 4.0. Kiểm tra thực tế đã phát hiện ảnh trùng mang nhãn mâu thuẫn, mã nhãn mà thẻ dữ liệu không ghi nghĩa, metadata sai, ảnh trùng giữa hai bộ — tức dữ liệu **cần được sửa có kiểm chứng**, không chỉ gộp lại. Bài toán trước hết là **tích hợp dữ liệu đa nguồn** (variety, veracity), không phải thiết kế mạng mới.
2. **Nghiên cứu AI y khoa thường thiếu hạ tầng tái lập được:** không biết mô hình huấn luyện trên phiên bản dữ liệu nào, có rò rỉ bệnh nhân giữa train/test không, ảnh trùng có bị tính hai lần không.
3. **Kiến trúc tham chiếu thường dùng dịch vụ đắt** (SageMaker GPU endpoint, HealthImaging, EMR cluster chạy liên tục). Đề tài chứng minh có thể đạt các thuộc tính cốt lõi — lưu trữ bền vững, ACID trên data lake, xử lý phân tán, phiên bản hóa, suy luận co giãn — với chi phí nằm trong AWS Free Tier, và **đo** cái giá phải trả.

---

## 2. Yêu cầu dẫn dắt thiết kế

Kiến trúc được chọn từ các yêu cầu sau, không từ một sơ đồ có sẵn:

| # | Yêu cầu | Hệ quả thiết kế |
|---|---|---|
| R1 | Chi phí ≈ 0 khi không dùng; ngân sách tháng ≤ $10 | **Không có máy chủ chạy 24/7.** Mọi thành phần là serverless hoặc bật theo job |
| R2 | Tích hợp nhiều nguồn, schema thay đổi theo thời gian | Bảng **Iceberg** (schema evolution, partition evolution) |
| R3 | Tái lập: biết chính xác dữ liệu nào tạo ra mô hình nào | **Iceberg snapshot + tag** làm `data_version`; mô hình ghi lại tag đó |
| R4 | Ghi đồng thời từ nhiều job mà không hỏng dữ liệu | Iceberg ACID + `MERGE INTO`; Lambda không ghi trực tiếp vào bảng phân tích |
| R5 | Mở rộng ngang được, và **chứng minh** được bằng số đo | Cùng mã Spark chạy trên 1 nút EC2 và Glue jobs nhiều worker |
| R6 | Huấn luyện GPU không có GPU trên AWS miễn phí | Colab T4 đọc shard từ S3, ghi kết quả về registry |
| R7 | Ứng dụng web cần tra cứu trạng thái một ảnh/job nhanh (ms), metadata linh hoạt theo từng nguồn | Kho **vận hành** document riêng (**MongoDB**), tách khỏi kho **phân tích** (Iceberg) |
| R8 | Bảo mật mặc định: không lưu key dài hạn trong mã, quyền tối thiểu | IAM role cho mọi thành phần trong AWS; mỗi thành phần đăng nhập MongoDB Atlas bằng chính IAM role của nó (`MONGODB-AWS`), không có mật khẩu Mongo (§8) |
| R9 | Màn hình web đọc lặp lại cùng dữ liệu (trạng thái job, kết quả, danh sách ca, số liệu dashboard) mà M0 có giới hạn thông lượng; thu hồi quyền phải có hiệu lực ngay | **Cache Redis** trước MongoDB/Athena, không phải nguồn sự thật; cùng chỗ giữ `perm_version` và rate limit (§6.14) |
| R10 | Nhiều Lambda, job Spark theo lịch và người dùng chạy đồng thời có thể làm cùng một việc hai lần (chạy trùng job, trừ ngân sách ε hai lần, kích hoạt hai mô hình, cùng chạy lại một truy vấn Athena khi cache hết hạn) | **Khóa phân tán** trên Redis để tránh làm trùng, kèm **fencing token** kiểm tra ở MongoDB để đảm bảo đúng kể cả khi khóa hết hạn hay Redis mất dữ liệu (§6.14.1) |

---

## 3. Lựa chọn kiến trúc và phương án đã cân nhắc

| Quyết định | Chọn | Phương án loại | Lý do |
|---|---|---|---|
| Định dạng bảng | **Apache Iceberg** trên S3, catalog **AWS Glue Data Catalog** | Parquet thường + manifest tự viết; Delta Lake; Hudi | Iceberg có ACID, time travel, tag/branch, schema evolution; được **Athena, Spark, Glue** hỗ trợ trực tiếp với Glue Catalog; không cần dịch vụ catalog riêng |
| Kho vận hành (metadata ảnh, trạng thái job, kết quả cho web) | **MongoDB Atlas M0** (miễn phí, đặt trên AWS `ap-south-1`) | DynamoDB; MongoDB tự cài trên EC2; DocumentDB; RDS | Document linh hoạt hợp với metadata khác nhau giữa các nguồn (nhãn gốc, thông tin thiết bị, QC lồng nhau); `$jsonSchema` validator, index phụ, aggregation cho dashboard; **MongoDB Spark Connector** đồng bộ sang lakehouse. Mongo trên EC2 vi phạm R1 (máy chạy 24/7); DocumentDB có chi phí nền. Đổi lại: M0 không có kết nối riêng tới VPC, giới hạn 512 MB và giới hạn thông lượng — xử lý ở §6.4 và §8 |
| Kho phân tích | **Iceberg + Athena** | DocumentDB, Redshift Serverless | Athena tính theo dữ liệu quét, Iceberg phân vùng → vài MB/truy vấn; Redshift/DocumentDB có chi phí nền |
| Engine xử lý | **Apache Spark 3.5 + Iceberg** — chạy **local/standalone trên EC2** (phát triển, job hằng ngày) và **AWS Glue jobs** (Glue 5.0, Spark 3.5; thí nghiệm mở rộng, có trần số worker) | EMR Serverless; EMR cluster; chỉ DuckDB/Pandas | Một mã nguồn, hai môi trường; Glue jobs trả theo DPU-giờ thực dùng, tính theo giây, không có chi phí nền, đọc Iceberg qua Glue Catalog sẵn. EMR Serverless là lựa chọn ban đầu nhưng bị chính sách tổ chức quản lý tài khoản chặn; EMR cluster có chi phí nền; DuckDB dùng làm **mốc so sánh** một nút |
| Cache | **Upstash Redis** (serverless, gói miễn phí, chọn vùng AWS `ap-south-1`, kết nối TLS qua Internet) | ElastiCache Serverless for Valkey; ElastiCache node `cache.t4g.micro`; chỉ cache trong `/tmp` của Lambda | ElastiCache Serverless có mức tối thiểu khoảng $6/tháng kể cả khi không dùng, node rẻ nhất khoảng $9/tháng, và gói Free Tier cũ không áp cho Serverless (theo trang giá AWS, kiểm tra lại). Quan trọng hơn: ElastiCache chỉ truy cập được trong VPC → Lambda phải vào VPC → muốn tới MongoDB Atlas M0 (chỉ có endpoint công khai) phải thêm NAT Gateway, trái R1. Upstash không có chi phí nền, nằm cùng vùng AWS, là dịch vụ quản lý ngoài như Atlas, kết nối TLS, mật khẩu trong SSM (Atlas thì dùng IAM, không mật khẩu). Cache trong `/tmp` không chia sẻ giữa các Lambda nên không dùng được cho thu hồi quyền |
| Thu nhận sự kiện | **S3 Event → SQS → Lambda** (có DLQ) | S3 → Lambda trực tiếp; Kinesis | SQS đệm khi upload dồn dập, retry có kiểm soát, miễn phí; Kinesis tính theo giờ shard |
| Đưa dữ liệu vận hành vào lakehouse | Lambda chỉ ghi MongoDB; Spark đọc **tăng dần** qua **MongoDB Spark Connector 10.x** theo watermark `updated_at`, rồi `MERGE INTO` bảng Iceberg | Lambda commit Iceberg trực tiếp; tệp sự kiện trung gian trên S3 | Một nguồn sự thật cho phía vận hành; tránh xung đột commit đồng thời và nhiều tệp nhỏ; thể hiện tích hợp NoSQL ↔ Spark ↔ lakehouse |
| Điều phối | **AWS Step Functions** (Standard) + **EventBridge Scheduler** | Airflow/MWAA; cron trên EC2 | 4.000 state transition/tháng luôn miễn phí; có tích hợp sẵn Glue jobs, Lambda, SSM; MWAA có chi phí nền cao |
| Định dạng dữ liệu huấn luyện | **WebDataset shard `.tar`** sinh từ bảng gold | JPEG lẻ; TFRecord; Parquet chứa bytes | Đọc tuần tự, ít request S3, hợp với PyTorch; đo so sánh ở E4 |
| Huấn luyện | **Colab Pro T4** | SageMaker Training GPU | Không có GPU miễn phí trên AWS |
| Phục vụ mô hình | **Lambda container (ECR) + ONNX Runtime CPU**, bất đồng bộ qua SQS | SageMaker real-time/async endpoint GPU; ECS Fargate | Không có chi phí nền, tự co giãn, nằm trong hạn mức miễn phí; đo độ trễ so với GPU ở E7 |
| Web | React (Vite) xuất tệp tĩnh trên **S3 + CloudFront**, **API Gateway HTTP API + Lambda**, **Cognito** | EC2/Amplify SSR | Không máy chủ; CloudFront luôn miễn phí trong hạn mức |
| Hạ tầng dạng mã | **AWS CDK (Python)** | Click tay trên console | Tạo/xóa toàn bộ bằng một lệnh, tránh tài nguyên quên tắt |

> **Nguyên tắc lưu ảnh:** **ảnh nằm ở S3, MongoDB chỉ giữ metadata, nhãn và đường dẫn ảnh** — không nhúng BinData, không GridFS. Đây cũng là điều kiện để vừa giới hạn 512 MB của M0.
>
> **Phương án dự phòng:** nếu vượt giới hạn M0 hoặc cần dữ liệu bệnh nhân thật, chuyển sang Atlas cụm trả phí có PrivateLink (hoặc DynamoDB) ở đúng vị trí "kho vận hành"; lakehouse và mã Spark không đổi.

---

## 4. Mục tiêu và câu hỏi nghiên cứu

### 4.1. Mục tiêu cụ thể

| # | Mục tiêu | Tiêu chí hoàn thành |
|---|---|---|
| O1 | Lakehouse Iceberg nhiều tầng (landing → bronze → silver → gold) | Truy vấn Athena được mọi bảng; time travel về snapshot cũ |
| O2 | Thu nhận đa nguồn có kiểm tra, idempotent | Nạp lại cùng một bộ dữ liệu không tạo bản ghi trùng |
| O3 | ETL Spark: QC, khử trùng lặp (chính xác + gần đúng), hợp nhất nhãn, chia tập theo nhóm, sinh shard | Data contract đạt; cùng đầu vào → cùng `data_version` checksum |
| O4 | Phiên bản hóa dữ liệu và dòng dõi (lineage) dữ liệu → mô hình → dự đoán | Từ một dự đoán truy ngược được tag dữ liệu, mã, mô hình |
| O5 | Huấn luyện 4 CNN + ensemble trên Colab T4 từ shard | Registry có mô hình kèm `data_version` và chỉ số |
| O6 | Suy luận serverless có Grad-CAM, độ tin cậy, giám sát drift | Demo end-to-end; đo độ trễ và chi phí/1.000 ảnh |
| O7 | Chứng minh mở rộng ngang | Số đo Spark 1 nút vs Glue jobs ở 1×–50× dữ liệu |
| O8 | Chi phí trong ngân sách | Chi phí thực tế từ Cost Explorer ≤ ngân sách §9.3 |
| O9 | Cơ sở dữ liệu MongoDB đầy đủ cho hệ thống (ảnh, ca khám, job, dự đoán, mô hình, người dùng, phân quyền nhị phân, audit) | Validator + index chạy được; dump mẫu nạp được và qua kiểm tra toàn vẹn (§6.4) |
| O10 | Kết nối và truy vấn MongoDB bằng PySpark | Bộ truy vấn Q1–Q10 (§6.11) chạy được trên prototype và trên Atlas; đo hiệu quả đẩy truy vấn xuống Mongo (E10) |
| O11 | Prototype chạy cục bộ và sửa dữ liệu có kiểm chứng | `docker compose up` dựng đủ MongoDB + Spark + R + Redis; mọi lỗi dữ liệu ở §6.12 có quy tắc sửa, bảng trước/sau và test |
| O12 | Thống kê bằng R | Báo cáo Quarto tái lập được theo `data_version` gồm phân tích A1–A8 (§6.13) |
| O13 | Phát lại lượt khám thời gian thực + drift trực tuyến (§6.15.1) | Dashboard trực tiếp chạy trong demo; phát hiện được sự cố đổi máy chụp, đo độ trễ phát hiện |
| O14 | Thẻ sức khỏe cho 5 bộ dữ liệu (§6.15.2) | 5 báo cáo tự động theo `data_version`, đã gửi tác giả các bộ dữ liệu |
| O15 | Thống kê chung có bảo vệ riêng tư (§6.15.3) | Truy vấn mẫu chạy được; ẩn ô nhỏ, nhiễu, ngân sách ε hoạt động; qua kiểm thử tấn công |
| O16 | Tìm ca tương tự (§6.15.4) | Top-10 trong < 1 s, lọc đúng theo quyền |
| O17 | Dòng thời gian bệnh nhân (§6.15.5) | Trang web + phân tích A8 |

### 4.2. Câu hỏi nghiên cứu

- **RQ1 — Tích hợp:** lakehouse Iceberg với bảng hợp nhất nhãn và khử trùng lặp xử lý được tính không đồng nhất của các bộ ROP công khai đến mức nào (tỉ lệ bản ghi hợp nhất được, số trùng lặp và rò rỉ phát hiện được)?
- **RQ2 — Mở rộng:** cùng một job Spark, khi dữ liệu tăng 1× → 10× → 50×, thời gian và chi phí trên 1 nút EC2 so với Glue jobs 2/4/8 worker thay đổi thế nào; điểm hòa vốn ở đâu?
- **RQ3 — Định dạng:** JPEG lẻ vs WebDataset vs Parquet-bytes ảnh hưởng thế nào đến tốc độ nạp dữ liệu và mức sử dụng GPU T4?
- **RQ4 — Phục vụ:** Lambda CPU (FP32/INT8) so với GPU (ước tính theo bảng giá công bố) chênh lệch độ trễ, chi phí bao nhiêu ở các mức tải?
- **RQ5 — Tái lập:** Iceberg tag/snapshot có thay thế được hệ thống phiên bản dữ liệu riêng (DVC/manifest tự viết) không, về độ chính xác tái lập và chi phí lưu trữ?
- **RQ6 (phụ) — Mô hình:** ensemble 4 CNN có cải thiện độ chính xác và tổng quát hóa chéo nguồn (leave-one-dataset-out) so với mô hình đơn không?
- **RQ7 — Chất lượng dữ liệu:** các lỗi dữ liệu thật (ảnh trùng mâu thuẫn nhãn, trùng giữa nguồn, metadata sai, rò rỉ bệnh nhân) làm sai lệch thống kê mô tả và chỉ số mô hình đến mức nào, và việc sửa dữ liệu có kiểm chứng giảm sai lệch đó bao nhiêu?
- **RQ8 — Tốc độ:** kiến trúc serverless chịu được luồng ảnh từ nhiều đơn vị cùng lúc đến mức nào (thông lượng, độ trễ, chi phí), và phát hiện drift trực tuyến báo được sự cố đổi thiết bị sau bao nhiêu ảnh, với tỉ lệ báo nhầm bao nhiêu?
- **RQ9 — Riêng tư:** khi ẩn ô nhỏ và thêm nhiễu differential privacy, thống kê chung giữa các đơn vị mất bao nhiêu độ chính xác ở từng mức ε?
- **RQ10 — Đồng thời:** khóa phân tán trên một Redis serverless (kèm fencing token) giảm được bao nhiêu việc làm trùng và chi phí thừa khi tải đồng thời, và có giữ được tính đúng (không vượt ngân sách ε, không có hai mô hình active) khi khóa hết hạn giữa chừng hoặc Redis mất kết nối không?
- **RQ11 — Giá trị của pipeline:** cùng một câu hỏi phân tích, trả lời trên dữ liệu gốc gộp thô so với trên dữ liệu đã qua pipeline (khử trùng, hợp nhất nhãn, sửa, phân vùng) khác nhau bao nhiêu về **độ đúng** của kết quả và **thời gian/chi phí** truy vấn?

---

## 5. Kiến trúc tổng thể

### 5.1. Sơ đồ

```mermaid
flowchart LR
    subgraph SRC[Nguồn]
        PUB[Bộ dữ liệu ROP công khai]
        UP[Upload web<br/>presigned URL]
        RP[ropctl replay<br/>phát lại lượt khám]
    end

    subgraph ING[Thu nhận · serverless]
        L0[(S3 landing/)]
        Q0[[SQS ingest + DLQ]]
        LI[Lambda ingest<br/>validate · SHA256 · strip EXIF · thumb]
        DDB[(MongoDB Atlas M0<br/>kho vận hành<br/>metadata · nhãn · URI ảnh)]
    end
    EV[(S3 landing/_colab<br/>embedding · đăng ký mô hình)]

    subgraph LAKE[Lakehouse · S3 + Iceberg + Glue Catalog]
        BR[(bronze.*)]
        SV[(silver.*)]
        GD[(gold.*<br/>+ WebDataset shards)]
        TAG{{Iceberg tag<br/>data_version}}
    end

    subgraph PROC[Xử lý · Spark]
        SF[Step Functions<br/>+ EventBridge Scheduler]
        EC2[Spark trên EC2<br/>phát triển · hằng ngày]
        GJ[Glue jobs Spark<br/>thí nghiệm mở rộng]
        DQ[Data contracts<br/>dq.results]
    end

    subgraph ML[Học máy]
        COL[Colab Pro T4<br/>embedding · huấn luyện · ensemble · ONNX]
        REG[(Model registry<br/>S3 models/ + Iceberg ml.models)]
    end

    subgraph SERVE[Phục vụ · serverless]
        CF[CloudFront + S3<br/>React]
        API[API Gateway + Lambda<br/>FastAPI · Cognito]
        RC[(Upstash Redis<br/>cache · perm_version · rate limit · khóa)]
        Q1[[SQS inference + DLQ]]
        LF[Lambda inference<br/>ECR image · ONNX · Grad-CAM]
        OUT[(S3 outputs/)]
        SNS[SNS]
    end

    ATH[Athena<br/>SQL · dashboard]
    CW[CloudWatch · Budgets · CloudTrail]

    PUB --> L0
    UP --> L0
    RP -->|tua thời gian| L0
    L0 -- event --> Q0 --> LI
    LI --> DDB
    SF --> EC2 & GJ
    DDB -->|Spark Connector<br/>đọc tăng dần| EC2
    EV --> EC2
    EC2 & GJ --> BR --> SV --> GD
    EC2 & GJ --> DQ
    EC2 -->|QC · nhãn thống nhất · dup_group| DDB
    GD --> TAG
    GD -->|shards| COL
    SV -->|ảnh chuẩn hóa| COL
    COL -->|embeddings · metrics| EV
    COL --> REG
    CF --> API --> Q1 --> LF
    REG --> LF
    LF --> OUT & DDB & SNS
    API --> DDB
    API <-->|cache-aside| RC
    LF -->|xóa key khi có kết quả| RC
    BR & SV & GD & REG --> ATH
    LI & LF & EC2 & GJ -.-> CW
```

### 5.2. Pipeline theo tầng

```text
Nguồn ảnh ROP (công khai + upload)
   ↓  S3 landing → SQS → Lambda ingest             kiểm tra, SHA256, xóa EXIF, thumbnail
   ↓  MongoDB (metadata · nhãn · URI ảnh · trạng thái) phục vụ web ngay; Spark Connector đồng bộ tăng dần vào lakehouse
bronze  (Iceberg)                                   1 dòng/ảnh: nguồn, đường dẫn S3, nhãn gốc, metadata kỹ thuật
   ↓  Spark: QC · dedup SHA256 + pHash + embedding · hợp nhất nhãn
silver  (Iceberg + ảnh chuẩn hóa trên S3)           ảnh crop FOV/resize, đặc trưng QC, embedding, nhãn thống nhất
   ↓  Spark: split theo nhóm · data contracts · shard
gold    (Iceberg + WebDataset)                      manifest train/val/test, thống kê, shard huấn luyện → TAG data_version
   ↓  Colab Pro T4                                  DenseNet · EfficientNet · MobileNet · Xception → ensemble → ONNX
ml.models (registry)                                mô hình gắn data_version, chỉ số, SHA256
   ↓  SQS → Lambda inference                        phân loại · Grad-CAM · confidence · cờ drift
MongoDB predictions → ml.predictions (Iceberg) + SNS   web, dashboard Athena, giám sát drift
```

### 5.3. Nguyên tắc

1. **Tách vận hành và phân tích.** MongoDB phục vụ truy vấn điểm (một ảnh, một job) và metadata linh hoạt cho web; Iceberg phục vụ quét lớn, lịch sử, huấn luyện. MongoDB → Iceberg đồng bộ tăng dần bằng Spark; chiều ngược lại chỉ đẩy các trường tóm tắt (QC, nhãn thống nhất, `dup_group`) để web hiển thị, không đẩy dữ liệu lớn.
2. **Landing bất biến.** Mọi tầng sau tính lại được từ `landing/`.
3. **Ảnh là đối tượng S3, bảng chỉ giữ tham chiếu** (`s3_uri`, `sha256`, kích thước). Không nhúng bytes trong bảng hay cơ sở dữ liệu (ngoại trừ shard huấn luyện ở gold, là định dạng đọc tuần tự).
4. **Phiên bản là tag Iceberg.** `data_version = dv-YYYYMMDD-N` là tag trỏ tới snapshot của `gold.manifest`; mô hình và dự đoán ghi tag đó.
5. **Không có chi phí nền.** Không máy chủ 24/7, không NAT Gateway, không endpoint chạy liên tục.
6. **Mọi job idempotent.** Chạy lại không tạo trùng (`MERGE INTO` theo khóa `image_id`).

---

## 6. Thiết kế chi tiết

### 6.1. Thu nhận

| Nguồn | Cách đưa vào |
|---|---|
| Bộ dữ liệu công khai | Lệnh `ropctl ingest --source <name>`: tải, kiểm tra checksum, `aws s3 sync` vào `landing/source=<name>/`, kèm tệp nhãn gốc và `LICENSE_AND_CITATION.md` |
| Upload web | API cấp **presigned PUT URL** (5 phút, giới hạn kích thước và content-type) → trình duyệt tải thẳng lên `landing/source=upload/` |

**Lambda `ingest`** (SQS batch ≤ 10, partial batch failure):
1. Kiểm tra magic bytes JPG/PNG/TIFF, ≤ 25 MB, giải mã được.
2. `image_id = sha256(bytes)` dùng làm `_id` của document → idempotent tự nhiên; trùng tuyệt đối bị nhận diện ngay bằng lỗi `DuplicateKeyError` khi `insert_one`.
3. Xóa EXIF/XMP **không mã hóa lại**, ghi `objects/bronze/`; sinh thumbnail WebP 256 px.
4. Ghi document `images` (metadata kỹ thuật, nguồn, đường dẫn S3, trạng thái `ingested`, `updated_at`) vào MongoDB.
5. Lỗi sau 3 lần → DLQ, cảnh báo CloudWatch.

### 6.2. Bố cục S3

```text
s3://rop-lake-{account}/
├── landing/source={src}/...                 # bytes gốc, bất biến
├── landing/_colab/kind={embedding|model|checkpoint}/...      # đầu ra từ Colab, nơi duy nhất Colab được ghi
├── objects/bronze/{image_id}.{ext}          # đã xóa metadata, giữ nguyên pixel
├── objects/thumbs/{image_id}.webp
├── objects/silver/pv={preprocess_version}/{image_id}.png
├── warehouse/                               # dữ liệu + metadata Iceberg (do Glue Catalog quản lý)
│   ├── bronze.db/  silver.db/  gold.db/  ml.db/  dq.db/
├── shards/{data_version}/split={train|val|test}/shard-{000000}.tar
├── shards/pv={preprocess_version}/shard-{000000}.tar   # toàn bộ ảnh silver, để Colab tính embedding
├── models/{model_name}/{model_version}/model.onnx | model.pt | metrics.json | model_card.md
├── outputs/{job_id}/{image_id}/gradcam.webp
└── athena-results/
```

Block Public Access, SSE-S3, versioning cho `models/`; lifecycle: xóa `athena-results/` sau 7 ngày, multipart dở dang sau 1 ngày, `landing/_colab/` sau khi đã merge 30 ngày.

### 6.3. Bảng Iceberg

| Bảng | Khóa / phân vùng | Nội dung |
|---|---|---|
| `bronze.images` | `image_id`; partition `source` | đường dẫn S3, nguồn, đường dẫn gốc, `patient_key` (nếu có), mắt, thiết bị, kích thước, nhãn gốc, `ingested_at` |
| `bronze.raw_labels` | `source`, `source_path` | nhãn gốc nguyên văn từ tệp CSV/JSON của từng bộ |
| `silver.label_map` | `source`, `raw_label`, `mapping_version` | ánh xạ sang nhãn thống nhất |
| `silver.images` | `image_id`; partition `source`, `bucket(16, image_id)` | QC (blur, brightness, contrast, fov_ratio, flags), `phash`, `dup_group`, nhãn thống nhất, `silver_uri`, `preprocess_version` |
| `silver.embeddings` | `image_id`, `embed_model` | vector 384/768 chiều (từ Colab) |
| `gold.manifest` | `image_id`; partition `split` | split, nhãn, nhóm, nguồn — **tag = `data_version`** |
| `gold.stats` | `data_version`, `dim` | phân bố nhãn/nguồn/thiết bị/QC theo split |
| `dq.results` | `run_id`, `check` | kết quả data contract (đạt/không, giá trị đo) |
| `ml.models` | `model_name`, `model_version` | `data_version`, siêu tham số, chỉ số, `onnx_sha256`, trạng thái (candidate/active/retired) |
| `ml.predictions` | `prediction_id`; partition `days(created_at)`, `model_version` | xác suất từng mô hình và ensemble, nhãn dự đoán, confidence, `drift_score`, `gradcam_uri` |
| `ops.pipeline_runs` | `run_id` | job, engine (ec2/glue/duckdb), số dòng vào/ra, thời gian, vCPU-giờ, chi phí ước tính, `fence` |

**Nhãn thống nhất:** `rop_binary` (tác vụ chính), `rop_stage` 0–5 và `plus_status` (khi nguồn có; không quy đổi được thì `null`, không đoán). Khả năng ánh xạ từng bộ ở §3.1 của `KHAO_SAT_BO_DU_LIEU_ROP.md`; cần chốt cách xử lý lớp "sẹo laser" (Shenzhen) và các chẩn đoán không phải ROP (Ostrava). Mỗi ảnh mang thêm cột `license` của nguồn để lọc khi xuất dữ liệu dẫn xuất.

**Bảo trì Iceberg** (job hằng tuần): `rewrite_data_files` (gộp tệp nhỏ), `expire_snapshots` (giữ snapshot có tag), `remove_orphan_files`.

### 6.4. Kho vận hành MongoDB

**Triển khai:** MongoDB Atlas **M0** (miễn phí) trên AWS, region `ap-south-1` (cùng region với S3/Lambda để giảm độ trễ). Database `rop_ops`.

**Vai trò phân định rõ:**

| MongoDB (vận hành) | Iceberg (phân tích) |
|---|---|
| Trạng thái hiện tại của từng ảnh/job, metadata linh hoạt theo nguồn, kết quả để web hiển thị | Lịch sử đầy đủ, quét toàn bộ, huấn luyện, phiên bản dữ liệu |
| Đọc/ghi theo `_id`, mili-giây | Quét theo phân vùng, giây–phút |
| Nguồn sự thật cho dữ liệu **phát sinh** (upload, job, dự đoán) | Nguồn sự thật cho dữ liệu **dẫn xuất** (QC, dedup, split, `data_version`) |

**Collection:**

| Collection | `_id` / trường chính | Index | Dùng cho |
|---|---|---|---|
| `datasets` | `name`, `version`, `license`, `citation`, `label_scheme`, `num_images` | `name+version` unique | danh mục nguồn |
| `images` | `_id = sha256`, `source`, `source_path`, `patient_key`, `eye`, `device`, `width`, `height`, `s3` {landing, bronze, thumb, silver}, `labels` {raw (giữ nguyên cấu trúc gốc của nguồn), unified}, `qc` {…}, `dup_group`, `status`, `updated_at` | `source+status`, `labels.unified.rop_binary`, `dup_group`, **`updated_at`** (cho đồng bộ tăng dần) | metadata, nhãn, URI ảnh, trạng thái |
| `jobs` | `_id = job_id`, `type`, `user_id`, `image_ids`, `model_version`, `status`, `progress`, `error`, `created_at`, `updated_at` | `status+created_at`, `user_id+created_at`, **TTL** 90 ngày trên `finished_at` | job suy luận |
| `predictions` | `image_id`, `job_id`, `model_version`, `data_version`, `probs` {densenet, effnet, mobilenet, xception, ensemble}, `pred`, `confidence`, `drift_score`, `gradcam_key`, `updated_at` | `image_id+model_version` unique, `updated_at` | kết quả hiển thị; đồng bộ sang `ml.predictions` |
| `models` | `_id = model_name:model_version`, `onnx_sha256`, `data_version`, `metrics`, `status` (candidate/active/retired) | `status` | con trỏ mô hình đang phục vụ; bản đầy đủ ở `ml.models` |
| `sync_state` | `_id = collection`, `watermark` (`updated_at` lớn nhất đã đồng bộ), `last_run_id`, `last_fence` (fencing token của lần ghi gần nhất, §6.14.1) | — | đồng bộ tăng dần sang lakehouse |
| `cases` | `org_id`, `case_code` (giả danh), `patient_key`, giới tính, `ga_weeks`, `birth_weight_g`, `pma_weeks`, `exam_date`, `device`, `eyes`, `n_images`, `created_by`, `consent_research_use` | `org_id+case_code` unique, `org_id+exam_date`, `patient_key+exam_date` | ca khám (một lượt khám của một bệnh nhân); `images.case_id` trỏ tới đây |
| `organizations` | `name`, `status`, `feature_mask` (Int64), `data_retention_days` | `name` unique | đơn vị sử dụng |
| `users` | `org_id`, `email`, `roles`, `grant_mask`, `deny_mask`, `effective_mask` (Int64), `perm_version`, `status` | `email` unique, `org_id` | tài khoản web |
| `permissions`, `roles` | bit quyền (0–22) và mask vai trò, sinh từ một sổ đăng ký duy nhất `permissions.json` | `bit` unique | phân quyền nhị phân theo `DE_XUAT_HE_THONG_WEBSITE.md` §9 |
| `support_grants` | `org_id`, `user_id`, `mask`, `reason`, `granted_by`, `expires_at` | `user_id+org_id`, **TTL** trên `expires_at` | quyền hỗ trợ tạm thời, chỉ đọc |
| `audit_logs` | `org_id`, `actor_id`, `action`, `target`, giá trị trước/sau (hex), `ip`, `at` | `org_id+at`, `target+at` | ghi mọi thay đổi quyền, kích hoạt mô hình |
| `image_vectors` | `_id = image_id`, `org_id`, `source`, `status`, nhãn tóm tắt, `backbone_version`, `vec` (BSON vector float32, 512 chiều) | Atlas Vector Search (lọc `org_id`, `status`) | tìm ca tương tự (§6.15.4) |
| `privacy_ledger` | `user_id`, `month`, `epsilon_used`, danh sách truy vấn mẫu đã chạy | `user_id+month` unique | ngân sách riêng tư (§6.15.3) |

**Phân quyền nhị phân:** `effective_mask = ((OR mask vai trò | grant_mask) & ~deny_mask) & organization.feature_mask`; kiểm tra quyền là một phép AND, truy vấn bằng `$bitsAllSet`. Quy tắc chống leo thang quyền (không cấp bit hệ thống 16–22 qua `grant_mask`, không cấp ngoài `0x1FFF` trong đơn vị, không tự sửa quyền, người cấp phải giữ bit đem cấp, nguyên tắc hai người khi kích hoạt mô hình) được kiểm tra tự động trên dữ liệu.

**Dữ liệu mẫu (đã làm, 21/12/2026):** thư mục `seed/` chứa dump `rop_ops` gồm 13 collection, khoảng 24 MB, dựng từ 5 bộ dữ liệu thật đã tải: 10.958 ảnh khác nhau (SHA256), 2.710 ca khám, 18 người dùng với các tình huống cấp/chặn quyền, 34 bản ghi audit; job, dự đoán và mô hình là **giả lập, có đánh dấu `simulated`**. Kèm `validators.json` ($jsonSchema), `mongo-init.js` (collection, validator, index, TTL), `load_seed.ps1` (nạp vào local hoặc Atlas) và `tools/check_seed.py` (kiểm tra validator, khóa trùng, tham chiếu chéo, tính lại toàn bộ quyền; đã thử với bản cố ý làm hỏng và bắt đủ lỗi). Chi tiết ở `seed/README.md`. Chưa nạp vào MongoDB thật.

**Ràng buộc và tính năng dùng:**
- `$jsonSchema` validator (`validationLevel: strict`) cho `images`, `cases`, `jobs`, `predictions`, `models`, `organizations`, `users`, `support_grants`, `audit_logs`; mask quyền bắt buộc là Int64 ≥ 0.
- **Ảnh không bao giờ nằm trong document** (không BinData, không GridFS); mỗi document `images` khoảng 1–3 KB → 100 nghìn ảnh ≈ 100–300 MB, vừa giới hạn 512 MB của M0. Embedding đầy đủ **không** lưu ở Mongo mà ở `silver.embeddings`; ngoại lệ duy nhất là một vector 512 chiều mỗi ảnh trong `image_vectors` để tìm ca tương tự (§6.15.4).
- Mọi ghi đều cập nhật `updated_at` (cần cho đồng bộ tăng dần); xóa là xóa mềm (`status = deleted`) để Spark thấy được.

**Đồng bộ MongoDB ↔ lakehouse (job `J1_sync_mongo`):**
1. Đọc `sync_state.watermark` của từng collection.
2. **MongoDB Spark Connector 10.x** đọc các document có `updated_at > watermark` (pipeline `$match` đẩy xuống phía Mongo), chỉ chọn trường cần.
3. `MERGE INTO bronze.images` / `ml.predictions` theo khóa; xóa mềm → đánh dấu trong Iceberg.
4. Commit Iceberg thành công rồi mới cập nhật watermark (nếu lỗi giữa chừng, chạy lại đọc lại cùng khoảng → `MERGE` idempotent nên không trùng).
5. Chiều ngược lại: sau J3/J4/J6, Spark ghi các trường tóm tắt (`qc`, `labels.unified`, `dup_group`, `split`) về `images` bằng connector ở chế độ `update` theo `_id`, chia lô nhỏ để không vượt giới hạn thông lượng M0.

**Giới hạn của M0 và cách xử lý:**

| Giới hạn | Xử lý |
|---|---|
| 512 MB dung lượng | Chỉ metadata; TTL cho `jobs`; theo dõi dung lượng trên dashboard, cảnh báo ở 70% |
| Giới hạn số kết nối và thông lượng thao tác (xem tài liệu Atlas hiện hành) | `MongoClient` khởi tạo ngoài handler Lambda để tái dùng, `maxPoolSize` nhỏ (2–5); đặt **reserved concurrency** cho Lambda ingest/inference (ví dụ 10) để chặn số kết nối; Spark ghi ngược theo lô có giới hạn tốc độ |
| Không có kết nối riêng tới VPC (PrivateLink/peering), Lambda có IP động | Xem §8 |
| Không có SLA, sao lưu tự động hạn chế | Job hằng tuần export collection sang Parquet trên S3 (đã có sẵn nhờ đồng bộ Iceberg); có thể dựng lại Mongo từ lakehouse + `landing/` |

### 6.5. Xử lý bằng Spark

**Môi trường:**
- **EC2** (Free Tier eligible, ví dụ `m7i-flex.large` 2 vCPU/8 GB hoặc `t3.small`), Docker image Spark 3.5 + `iceberg-spark-runtime` + `iceberg-aws-bundle`, catalog Glue, IAM instance profile. Chỉ bật khi Step Functions gọi, tự tắt khi xong.
- **AWS Glue jobs** (cùng mã PySpark; Glue 5.0 chạy Spark 3.5 và đọc/ghi Iceberg qua `--datalake-formats iceberg`; script ở `code/`, thư mục tạm ở `tmp/`): giới hạn bằng số worker (G.1X, 2/4/8 worker) và `Timeout`; chỉ dùng cho thí nghiệm E3 và khi dữ liệu vượt 1 nút. Không chạy được Docker image riêng như EMR Serverless, nên thư viện thêm phải đóng gói qua `--additional-python-modules`.
- **Mốc so sánh:** cùng logic viết bằng DuckDB/Polars một tiến trình.

| Job | Xử lý | Ghi vào |
|---|---|---|
| `J1_sync_mongo` | MongoDB Spark Connector đọc tăng dần theo `updated_at` (§6.4), `MERGE INTO bronze.images` / `ml.predictions`; gộp đầu ra Colab từ `landing/_colab/` vào `silver.embeddings`, `ml.models` | bronze, silver, ml |
| `J2_parse_labels` | Đọc nhãn gốc từng nguồn (bộ đọc theo plugin), join ảnh, áp `label_map` | `bronze.raw_labels`, `silver.images.labels` |
| `J3_quality` | `mapInPandas` giải mã ảnh: phương sai Laplacian, độ sáng/tương phản, tỉ lệ FOV, ảnh hỏng | `silver.images.qc` |
| `J4_dedup` | SHA256 (chính xác) → pHash + LSH theo băng bit (chỉ để **lọc ứng viên**, vì khảo sát cho thấy pHash trên ảnh đáy mắt đã crop/resize cho nhiều kết quả sai) → xác nhận bằng tương quan chi tiết mạch máu vùng trung tâm và/hoặc cosine embedding, ngưỡng hiệu chỉnh bằng các cặp trùng đã biết (Shenzhen ↔ ROP-VL); gom `dup_group` bằng connected components (GraphFrames) | `silver.images.dup_group` |
| `J5_preprocess` | Crop FOV, resize 512 px giữ tỉ lệ + padding, chuẩn hóa màu theo `preprocess_version`; đóng gói ảnh silver thành shard cho Colab tính embedding | `objects/silver/`, `shards/pv=…/`, `silver.images` |
| `J6_split` | Chia theo nhóm (`patient_key`, nếu không có thì `dup_group`), phân tầng theo nhãn + nguồn; giữ một nguồn làm test ngoài | `gold.manifest` |
| `J7_contracts` | Data contracts (§6.6); không đạt → dừng, không tạo tag | `dq.results` |
| `J8_shard_tag` | Sinh WebDataset shard 200–500 MB, `gold.stats`, tạo **tag Iceberg** `data_version` | `shards/`, `gold.*` |
| `J9_drift` (định kỳ) | So phân bố QC + embedding của ảnh mới với train (PSI, KS, khoảng cách MMD) | `ml.drift`, cảnh báo |
| `J10_maintenance` (tuần) | Compaction, expire snapshots, orphan files | — |

**Điều phối:** Step Functions state machine `build_data_version`: J1 → J2 → (J3 ∥ J4 sau khi có embedding) → J5 → J6 → J7 → J8, mỗi bước có retry và ghi `ops.pipeline_runs`; tham số `engine=ec2|glue`. EventBridge Scheduler chạy J1 hằng giờ khi có sự kiện mới, J9 hằng ngày, J10 hằng tuần.

### 6.6. Chất lượng dữ liệu và dòng dõi

**Data contracts** (bắt buộc trước khi tạo tag): không `dup_group`/`patient_key` nằm ở hai split; mọi ảnh trong split có `rop_binary`; tỉ lệ QC kém < ngưỡng; mọi `silver_uri` tồn tại; số dòng manifest = số mẫu trong shard; phân bố nhãn mỗi split lệch không quá ngưỡng so với tổng thể.

**Dòng dõi:** `ml.predictions.model_version` → `ml.models.data_version` (tag) → snapshot `gold.manifest` → `silver.images` (`preprocess_version`, `mapping_version`) → `bronze.images` → `landing/` (SHA256). Kèm `code_commit` ở mọi bước. Một truy vấn Athena trả lời: *"dự đoán này đến từ mô hình nào, huấn luyện trên những ảnh nào?"*

### 6.7. Colab Pro T4

| Việc | Thiết kế |
|---|---|
| Truy cập AWS | IAM user `colab-trainer`, quyền hẹp: chỉ đọc `shards/*`, chỉ ghi `landing/_colab/*`; không đọc `objects/`, không ghi thẳng `models/`. Colab **không** kết nối trực tiếp MongoDB. Key trong **Colab Secrets**, xoay vòng hằng tháng, theo dõi CloudTrail |
| Embedding (batch GPU) | Backbone pretrained đóng băng tính embedding cho toàn bộ silver (đọc từ `shards/pv=…/`) → ghi Parquet vào `landing/_colab/kind=embedding/` → Spark merge vào `silver.embeddings` |
| Nạp dữ liệu | Đồng bộ shard của `data_version` về đĩa Colab một lần/phiên, kiểm tra SHA256, đọc bằng `webdataset` |
| Mô hình | `timm`: DenseNet-121, EfficientNet-B0, MobileNetV3-Large, Xception (pretrained ImageNet), 512 px (hoặc 384), AMP fp16; checkpoint mỗi epoch lên `landing/_colab/kind=checkpoint/`, resume khi mất phiên |
| Ensemble | Trung bình; weighted voting (trọng số tối ưu trên val); stacking logistic regression trên xác suất val; temperature scaling để hiệu chỉnh |
| Xuất | ONNX opset 17 (sai khác PyTorch↔ONNX < 1e-4), tùy chọn INT8 động; model card |
| Đăng ký | Ghi `model.onnx`, `metrics.json`, model card và bản ghi đăng ký vào `landing/_colab/kind=model/` → J1 kiểm SHA256, chép mô hình sang `models/`, merge vào `ml.models` và tạo document `models` (candidate) trong Mongo; admin chuyển `active` qua API |

### 6.8. Phục vụ mô hình

```mermaid
sequenceDiagram
    participant U as Web / Notebook
    participant A as API Lambda
    participant D as MongoDB
    participant Q as SQS inference
    participant L as Lambda inference
    participant S as S3
    participant N as SNS
    U->>A: POST /predict {image_id}
    A->>D: jobs.put(queued)
    A->>Q: message {job_id, image_id, model_version}
    A-->>U: 202 {job_id}
    Q->>L: batch
    L->>S: ảnh bronze + model.onnx (cache /tmp)
    L->>L: preprocess(pv) → 4 ONNX → ensemble → Grad-CAM → drift score
    L->>S: outputs/{job_id}/gradcam.webp
    L->>D: predictions.upsert, jobs=succeeded
    L->>N: publish
    U->>A: GET /jobs/{job_id}
    A-->>U: kết quả + presigned URL Grad-CAM
```

- Lambda container 3–4 GB RAM, timeout 120 s; Grad-CAM trên một mô hình đại diện (ghi rõ mô hình nào), tính theo yêu cầu.
- Confidence = xác suất ensemble đã hiệu chỉnh + độ bất đồng giữa 4 mô hình; QC kém hoặc drift cao → cờ "độ tin cậy thấp".
- Hạn mức Lambda miễn phí 400.000 GB-giây/tháng: 3 GB × ~5 s ≈ 15 GB-giây/ảnh → khoảng 25 nghìn ảnh/tháng (đo lại).

### 6.9. Web, API, dashboard

- React (Vite) xuất tệp tĩnh trên S3 + CloudFront (OAC, chặn truy cập bucket trực tiếp); API Gateway HTTP API + Lambda FastAPI (Mangum); Cognito nhóm `admin`/`viewer`.
- Trang: upload, kết quả + Grad-CAM, **Data Explorer** (lọc theo nguồn/nhãn/QC/split, xem cặp trùng lặp), **Lineage** (từ dự đoán → dữ liệu), **Pipeline runs** (thời gian, chi phí mỗi job), **Drift**.
- Số liệu dashboard: truy vấn Athena đã lưu, chạy theo lịch, kết quả nhỏ cache ở S3; không quét lakehouse mỗi lần mở trang.

### 6.10. Vận hành

AWS CDK tạo/xóa toàn bộ; GitHub Actions (lint, pytest, test tái lập `data_version`, test PyTorch↔ONNX, build image → ECR); CloudWatch Logs retention 7–14 ngày, metric tùy chỉnh (thông lượng ingest, độ sâu hàng đợi, độ trễ suy luận, lỗi); CloudTrail cho truy cập S3 bằng key Colab; Lambda hằng đêm dừng EC2 có tag `auto-stop=true`.

### 6.11. Kết nối và truy vấn MongoDB bằng PySpark

**Kết nối:** MongoDB Spark Connector 10.x (`org.mongodb.spark:mongo-spark-connector_2.12:10.x`), định dạng `mongodb`. URI lấy từ biến môi trường `MONGO_URI`. Trên AWS, URI không chứa mật khẩu: `mongodb+srv://<cluster>/?authSource=%24external&authMechanism=MONGODB-AWS`, driver tự lấy credentials tạm của IAM role `rop-spark` mà Glue job đang chạy. Role này là một database user trên Atlas, đọc được cả `rop_ops` (Q9 cần `users`, `roles`) nhưng chỉ ghi `images`, `image_vectors`, `sync_state`, `models` (§8). Glue job không nhận biến môi trường tùy ý: URI truyền vào bằng tham số job `--MONGO_URI`, script đặt vào `os.environ` trước khi tạo session. Prototype dùng Mongo local không xác thực. Phía Java, driver dùng AWS SDK nếu có trên classpath (Glue có sẵn) để lấy credentials của role; điều này sẽ được xác nhận ở lần chạy Glue job đầu tiên.

```python
spark = (SparkSession.builder.appName("rop-mongo")
         .config("spark.jars.packages", "org.mongodb.spark:mongo-spark-connector_2.12:10.4.0")
         .config("spark.mongodb.read.connection.uri", os.environ["MONGO_URI"])
         .getOrCreate())

def read(coll, pipeline=None, schema=None):
    r = spark.read.format("mongodb").option("database", "rop_ops").option("collection", coll)
    if pipeline: r = r.option("aggregation.pipeline", json.dumps(pipeline))   # đẩy $match/$project xuống Mongo
    return (r.schema(schema) if schema else r).load()

images = read("images", [{"$match": {"status": "ingested"}},
                         {"$project": {"source": 1, "device": 1, "case_id": 1, "labels.unified": 1, "qc": 1, "dup_group": 1}}])
```

**Nguyên tắc:**
- **Schema khai báo tường minh** cho các trường dùng chung. `labels.raw` khác nhau theo nguồn nên đọc thành chuỗi JSON, không để connector tự suy schema (suy từ mẫu dễ sai khi nguồn mới có trường lạ).
- **Đẩy lọc xuống Mongo** (`aggregation.pipeline` với `$match`, `$project`) để giảm dữ liệu kéo về; đọc tăng dần theo `updated_at > watermark` (J1).
- **Mask quyền (Int64)** đọc thành `LongType`, kiểm tra bit bằng `F.col("effective_mask").bitwiseAND(1 << 13) != 0`.
- **Không truy vấn trực tiếp Atlas M0 cho phân tích nặng:** J1 chép sang Parquet/Iceberg, các truy vấn lớn chạy trên bản đó; chỉ Q1–Q3 chạy trực tiếp để đo (E10).

**Bộ truy vấn chuẩn** (notebook `notebooks/pyspark_mongo_queries.ipynb`; mỗi truy vấn ghi kết quả ra `gold.stats` hoặc Parquet cho R):

| # | Câu hỏi | Kỹ thuật |
|---|---|---|
| Q1 | Số ảnh, ca khám, bệnh nhân theo nguồn và trạng thái (`ingested`/`excluded`) | `groupBy` + đẩy `$match` xuống Mongo |
| Q2 | Phân bố nhãn thống nhất (`rop_binary`, `rop_stage`, `plus_status`, `treated`) theo nguồn và thiết bị | `groupBy` nhiều chiều, `cube` |
| Q3 | Ca có ROP theo nhóm tuổi thai và cân nặng lúc sinh | join `images` ↔ `cases`, `Bucketizer` |
| Q4 | Nhóm trùng (`dup_group`) có ảnh từ nhiều nguồn hoặc nhiều bệnh nhân; cặp mâu thuẫn nhãn | `explode(also_seen_at)`, `collect_set` |
| Q5 | Chất lượng ảnh (độ sáng, độ nét) theo thiết bị và độ phân giải; tỉ lệ cờ QC | `percentile_approx`, `groupBy` |
| Q6 | Theo dõi bệnh nhân qua các lượt khám: thay đổi giai đoạn giữa hai lần khám liên tiếp | Window `lag` theo `patient_key` sắp theo `exam_date` |
| Q7 | Ma trận nhầm lẫn và độ tin cậy của dự đoán so với nhãn, theo nguồn và thiết bị | join `predictions` ↔ `images` |
| Q8 | Dự đoán ngoài phân bố (`ood_flag`, `drift_score`) theo thiết bị và theo tuần | `window` thời gian |
| Q9 | Ai đang có quyền X trong mỗi đơn vị; người dùng có quyền khác vai trò mặc định (có grant/deny) | phép AND bit trên `LongType` |
| Q10 | Hoạt động hệ thống: job theo trạng thái, thời gian chạy p50/p95, người dùng tạo ca nhiều nhất | `percentile_approx`, join `audit_logs` |

**Đáp án chuẩn để kiểm độ đúng:** bảng `ref.query_answers` ghi kết quả đúng của các truy vấn đếm được bằng tay hoặc bằng cách độc lập với pipeline (số tệp, số ảnh khác nhau theo SHA256, số bệnh nhân theo nguồn, số ảnh trùng giữa nguồn và số cặp khác nhãn, phân bố nhãn sau khi bỏ ảnh mâu thuẫn), mỗi dòng có cách kiểm và người/ngày kiểm. Mỗi lần chạy Q1–Q10, test so kết quả với bảng này; sai lệch là lỗi, không phải số đo. Bảng dùng lại ở E19.

**Ghi ngược:** sau J3/J4/J6, kết quả tóm tắt (`qc`, `dup_group`, `split`) ghi về `images` bằng `.mode("append").option("operationType", "update").option("idFieldList", "_id")`, theo lô nhỏ để không vượt giới hạn thông lượng M0.

### 6.12. Prototype cục bộ và sửa dữ liệu

**Prototype cục bộ** (chạy trước khi lên AWS, không tốn chi phí): `docker compose` gồm
- `mongo` (MongoDB 7, nạp dump `seed/` bằng `load_seed.ps1`);
- `spark` (Spark 3.5 + PySpark + Mongo connector + Iceberg với catalog Hadoop trên thư mục cục bộ thay cho Glue/S3);
- `r` (R 4.x + các gói ở §6.13, Quarto);
- `redis` (Redis 7, thay cho Upstash, §6.14).

Cùng mã job chạy trên prototype và trên AWS, chỉ khác cấu hình catalog và URI. Dữ liệu ảnh thật đã tải nằm ở `data/raw/` đóng vai `landing/`.

**Nguyên tắc sửa dữ liệu:**
- **Không sửa tầng gốc:** `landing/` và `bronze` giữ nguyên; mọi sửa đổi nằm ở `silver` và có thể truy ngược.
- **Sửa bằng quy tắc có phiên bản** (`repair_rules`, `repair_version`), không sửa tay từng bản ghi. Mỗi lần chạy ghi `dq.repairs` (bản ghi, trường, giá trị trước, giá trị sau, quy tắc, `run_id`).
- **Ba cách xử lý:** *sửa* khi biết giá trị đúng; *đánh cờ* khi nghi ngờ nhưng vẫn dùng được; *cách ly* (`status = excluded`, kèm lý do) khi không thể biết giá trị đúng. Không đoán nhãn.
- **Mỗi quy tắc có test** trên các trường hợp thật đã biết, và một số đếm kỳ vọng làm data contract.

**Các lỗi đã phát hiện trên dữ liệu thật và cách sửa** (số liệu từ khảo sát `KHAO_SAT_BO_DU_LIEU_ROP.md`):

| Lỗi | Số lượng | Cách xử lý | Job |
|---|---|---|---|
| Ảnh trùng tuyệt đối mang nhãn mâu thuẫn | 24 ảnh (Ostrava 19 — bệnh nhân 40/41, Shenzhen 3, HVDROPDB 1, ROP-VL 1) | Cách ly cả nhóm; giữ trong `dq` để báo cáo | J4 |
| Ảnh trùng giữa nguồn (Shenzhen ↔ ROP-VL) | 22 cặp, 4 cặp khác nhãn, 8 cặp khác mắt | Gộp chung `dup_group`, chỉ giữ một bản cho huấn luyện; cặp khác nhãn cách ly | J4 |
| Mã nhãn thẻ dữ liệu không ghi (Ostrava DG13; bài gốc định nghĩa là viêm hắc võng mạc do Toxoplasma) | 114 ảnh, 1 bệnh nhân | Cách ly; giữ ngoài các tập vì cách chia đã chốt | J2 |
| Ảnh PNG mang đuôi `.jpg` (Shenzhen) | 536 tệp | Sửa: định dạng lấy theo magic bytes, không theo đuôi | ingest |
| Metadata ngoài khoảng hợp lý (FARFUM cân nặng 29 g/27 g, tuổi thai 16/9 tuần; Shenzhen cân nặng 0 và trống) | 2 + 2 bệnh nhân | Đặt `null` + cờ; không suy đoán giá trị | J2 |
| Giới tính không khớp giữa tên tệp và bảng (Ostrava bệnh nhân 108) | 1 lượt khám | Lấy theo bảng metadata, cờ `source_inconsistency` | J2 |
| PMA làm tròn trong tên tệp, có phần lẻ trong bảng (Ostrava) | 55 lượt khám | Sửa: lấy giá trị bảng (chính xác hơn) | J2 |
| Chữ in đè đặc trưng theo máy (Ostrava D2/D3) | 3.426 ảnh | Dùng bản `images_stack_without_captions` | ingest |
| EXIF chứa ngày khám và serial máy (FARFUM, Ostrava D3) | 2.507 ảnh | Xóa EXIF không mã hóa lại | ingest |
| Mask phân đoạn không nhị phân (HVDROPDB máy Neo) | 150 mask | Ngưỡng hóa, ghi ngưỡng vào `preprocess_version` | J5 |
| Có thể là sinh đôi (cùng giới, tuổi thai, cân nặng) | Ostrava 14 cặp, FARFUM 5 cặp | Gộp thành một nhóm khi chia tập | J6 |
| Không có ID bệnh nhân (HVDROPDB) | 329 ảnh | Chia tập theo `dup_group`; không dùng làm test ngoài | J6 |

**Bằng chứng sửa đúng:**
- **Bảng trước/sau** cho từng quy tắc (số bản ghi bị ảnh hưởng, phân bố nhãn trước/sau).
- **Test hồi quy** trên các trường hợp đã biết (ví dụ: 19 ảnh của bệnh nhân 40/41 phải bị cách ly).
- **Thí nghiệm E11** (§7.1): đo mức chỉ số mô hình bị thổi phồng khi không sửa.

### 6.13. Thống kê bằng R

**Vai trò:** R làm phần thống kê suy luận và báo cáo, nơi Spark không mạnh. Spark tổng hợp dữ liệu lớn thành bảng nhỏ; R đọc bảng đó.

**Luồng dữ liệu:** PySpark (Q1–Q10, J8) → Parquet ở `gold/stats/` (hoặc Iceberg qua Athena) → R đọc bằng `arrow` → báo cáo **Quarto** (`reports/rop_stats.qmd`) render ra HTML/PDF. Tên tệp báo cáo gắn `data_version`, nên mỗi phiên bản dữ liệu có đúng một báo cáo tái lập được. R không kết nối thẳng vào MongoDB vận hành.

**Gói:** `arrow`, `dplyr`, `tidyr`, `ggplot2`, `gtsummary` (bảng mô tả), `rstatix` (kiểm định, hiệu chỉnh đa so sánh), `lme4`/`glmmTMB` (mô hình hỗn hợp), `pROC` (AUC, DeLong), `irr` (kappa), `boot`, `quarto`.

**Phân tích:**

| # | Phân tích | Phương pháp | Đơn vị phân tích |
|---|---|---|---|
| A1 | Mô tả từng nguồn: giới tính, tuổi thai, cân nặng, số lượt khám, phân bố nhãn, thiết bị | `gtsummary`; trung vị (IQR) cho biến lệch | Bệnh nhân |
| A2 | So sánh đặc điểm giữa các nguồn (tuổi thai, cân nặng, tỉ lệ ROP) | Kruskal–Wallis + Dunn (hiệu chỉnh Holm); χ² hoặc Fisher; báo cáo cỡ hiệu ứng (ε², Cramér's V) | Bệnh nhân |
| A3 | Chất lượng ảnh theo thiết bị (độ nét, độ sáng) | Mô hình hỗn hợp tuyến tính, hiệu ứng ngẫu nhiên theo bệnh nhân (nhiều ảnh/bệnh nhân không độc lập) | Ảnh lồng trong bệnh nhân |
| A4 | Kiểm tra tính hợp lý của dữ liệu: liên quan giữa tuổi thai, cân nặng và ROP | Hồi quy logistic hỗn hợp, hiệu ứng ngẫu nhiên theo nguồn; kỳ vọng tuổi thai/cân nặng thấp thì nguy cơ cao hơn — nếu ngược lại là dấu hiệu lỗi dữ liệu | Bệnh nhân |
| A5 | Ảnh hưởng của sửa dữ liệu: phân bố trước/sau; mức đồng thuận nhãn trên các cặp trùng giữa nguồn | Bảng trước/sau; Cohen's kappa trên 22 cặp Shenzhen ↔ ROP-VL (cỡ mẫu nhỏ, báo cáo khoảng tin cậy) | Ảnh |
| A6 | Đánh giá mô hình | AUC kèm CI bootstrap 95%; DeLong khi so hai mô hình; McNemar; đường hiệu chỉnh; theo nguồn và leave-one-dataset-out | Ảnh, gộp về bệnh nhân khi báo cáo chính |
| A7 | Phân tích số đo hệ thống E1–E19 | Trung vị và IQR trên ≥ 5 lần chạy; hồi quy log(thời gian) theo log(kích thước dữ liệu) × engine để ước lượng hệ số mở rộng và điểm hòa vốn; Wilcoxon cặp khi so hai cấu hình | Lần chạy |
| A8 | Dòng thời gian bệnh nhân (§6.15.5) | Mô tả thời điểm ROP theo PMA; Kaplan–Meier theo nhóm tuổi thai; chỉ mô tả | Bệnh nhân |

**Lưu ý thống kê:**
- **Phân tích ở mức bệnh nhân** khi câu hỏi là về bệnh nhân, để tránh coi nhiều ảnh của cùng một bệnh nhân là quan sát độc lập.
- **Hiệu chỉnh đa so sánh** bằng Holm.
- **Báo cáo cỡ hiệu ứng và khoảng tin cậy**, không chỉ p-value.
- **Nhóm rất nhỏ** (AP-ROP 1 bệnh nhân, ROP GĐ3 Ostrava 2 bệnh nhân) chỉ mô tả, không kiểm định.

### 6.14. Cache Redis

**Nguyên tắc:** Redis **chỉ là cache**, không phải nguồn sự thật. MongoDB (vận hành) và Iceberg (phân tích) vẫn là nơi lưu chính. Mất Redis thì hệ thống chậm hơn nhưng vẫn đúng: API bắt lỗi kết nối và đọc thẳng MongoDB. Hàng đợi vẫn là **SQS** (bền, có DLQ, miễn phí), không chuyển sang Redis.

**Dùng cho:**

| Dữ liệu | Key | TTL | Xóa khi |
|---|---|---|---|
| Trạng thái job (giao diện hỏi lặp lại `GET /jobs/{id}`) | `job:{job_id}:v1` | 10 s khi đang chạy, 1 giờ khi xong | Lambda inference ghi kết quả |
| Kết quả và chỉ số theo ảnh | `pred:{org}:{image_id}:{model_version}` | 1 giờ | Có dự đoán mới hoặc đổi mô hình active |
| Trang đầu danh sách ca theo đơn vị | `cases:{org}:p1:v{n}` | 5 phút | Tạo/sửa ca (tăng `v{n}` của đơn vị) |
| Số liệu dashboard (kết quả nhỏ của truy vấn Athena đã lưu) | `dash:{query_id}:{data_version}` | Đến lần chạy lịch kế tiếp | Có `data_version` mới |
| Mô hình đang active | `model:active` | 5 phút | Kích hoạt mô hình khác |
| Phiên bản quyền của người dùng | `perm:{user_id}` = `{mask, version}` | 15 phút (bằng thời hạn token) | Mọi thay đổi quyền (cùng lúc ghi `audit_logs`) |
| Rate limit | `rl:{user_id}:{route}:{phút}` | 60 s | Tự hết hạn |

**Cách làm:**
- **Cache-aside:** đọc Redis → trượt thì đọc MongoDB rồi ghi vào Redis. Ghi vào MongoDB trước, sau đó xóa key (không cập nhật key), tránh cache giữ giá trị cũ khi hai lần ghi chen nhau.
- **Thu hồi quyền ngay:** API so `pv` trong token với `perm:{user_id}`. Lệch thì từ chối (`401 perm_stale`), giao diện tự lấy token mới. Đây là cách làm ở `DE_XUAT_HE_THONG_WEBSITE.md` §9, áp nguyên sang AWS.
- **Rate limit:** `INCR` + `EXPIRE` theo người dùng và route (upload, predict, đăng nhập). Mục đích chính là **bảo vệ giới hạn thông lượng của M0** và hạn mức Lambda khỏi một client gửi dồn dập.
- **Không cache:** ảnh và bản đồ Grad-CAM (dùng presigned URL S3 và CloudFront), dữ liệu lớn, danh sách người dùng.
- **Key có `org_id`** để không lẫn dữ liệu giữa các đơn vị. Mọi key đều có TTL.

**Hạn mức miễn phí Upstash** (khoảng 500 nghìn lệnh/tháng, 256 MB, 10 GB băng thông; số liệu theo trang giá Upstash, có thể đổi): mỗi request API dùng khoảng 2 lệnh (kiểm tra quyền + đọc cache) → khoảng 200 nghìn request/tháng, đủ cho demo và thí nghiệm. Vượt hạn mức thì Upstash trả lỗi; API coi như cache trượt và đọc MongoDB. Đếm lệnh mỗi ngày ghi vào CloudWatch; đạt 80% hạn mức thì cảnh báo và có thể tắt cache bằng cờ trong SSM.

**Prototype cục bộ:** thêm container `redis:7` vào docker compose (§6.12). Mã chỉ khác URI.

#### 6.14.1. Khóa phân tán

**Vấn đề:** hệ thống không có máy chủ chạy liên tục để điều phối, nên nhiều tiến trình độc lập có thể đụng nhau: EventBridge gọi J1 hằng giờ trong khi lần trước chưa xong; hai quản trị viên cùng bấm kích hoạt mô hình; một người gửi song song nhiều truy vấn thống kê chung; một key dashboard hết hạn và hàng chục request cùng chạy lại một truy vấn Athena (tốn tiền theo dữ liệu quét).

**Nguyên tắc — tách "hiệu quả" và "đúng":**
- Khóa Redis chỉ nhằm **tránh làm trùng** (tiết kiệm Lambda, Athena, EC2). Redis vẫn không phải nguồn sự thật.
- **Tính đúng** do MongoDB bảo đảm bằng **fencing token** và cập nhật có điều kiện. Lý do: khóa có thời hạn có thể hết hạn khi tiến trình giữ khóa bị treo (Lambda chậm, Spark GC dài), và Upstash là một cụm có sao chép bất đồng bộ nên khi chuyển nút có thể mất khóa vừa đặt. Khi đó hai tiến trình cùng nghĩ mình giữ khóa; fencing token làm cho lần ghi của tiến trình cũ bị từ chối.
- Không dùng Redlock (cần ≥ 3 Redis độc lập, không có trong gói miễn phí, và vẫn cần fencing để đúng).
- Chỗ nào đã idempotent thì **không dùng khóa**: ingest dùng `_id = sha256` (§6.1) nên SQS giao trùng không gây hại.

**Cách làm:**
- **Lấy khóa:** `SET lock:{tên} {token_ngẫu_nhiên} NX PX {ttl}`; nếu được, `INCR fence:{tên}` lấy fencing token tăng dần (gộp hai lệnh trong một script Lua để một lượt gọi).
- **Nhả khóa:** script Lua so `token` rồi mới `DEL` — không xóa nhầm khóa của tiến trình khác khi khóa của mình đã hết hạn.
- **Gia hạn (heartbeat):** job dài (Spark) gọi script Lua so `token` rồi `PEXPIRE` mỗi ttl/3; gia hạn thất bại → job tự dừng trước khi ghi.
- **Fencing ở MongoDB:** mọi lần ghi được bảo vệ mang `fence`; MongoDB chỉ nhận khi `fence` lớn hơn giá trị đã ghi: `update_one({_id: X, last_fence: {$lt: f}}, {$set: {..., last_fence: f}})`. Không khớp → tiến trình biết mình đã mất khóa.
- **Redis không truy cập được:** việc chỉ cần hiệu quả thì bỏ khóa và vẫn chạy (chấp nhận làm trùng) hoặc để Step Functions thử lại sau; việc cần đúng vẫn đúng nhờ điều kiện ở MongoDB. Phương án so sánh: lease trong collection `ops.locks` (document có `expires_at`, lấy bằng `find_one_and_update`), dùng ở E18.

| Khóa | Bảo vệ | TTL | Nếu không khóa | Bảo đảm đúng ở MongoDB |
|---|---|---|---|---|
| `lock:job:{J}` | Một lần chạy mỗi job Spark (J1–J11) tại một thời điểm | 10 phút, heartbeat | EC2 bật hai lần, đọc trùng dữ liệu tăng dần, Iceberg commit xung đột phải thử lại | `sync_state` (checkpoint đồng bộ) cập nhật có điều kiện trên `last_fence`; `ops.pipeline_runs` (Iceberg) ghi kèm fence |
| `lock:model:activate` | Kích hoạt mô hình (nguyên tắc hai người) | 30 s | Hai mô hình cùng `active` | Cập nhật `models` có điều kiện trên `registry_version`; index unique một phần `{status: "active"}` |
| `lock:eps:{user_id}` | Một truy vấn thống kê chung đang chạy cho mỗi người | 60 s | Gửi song song để vượt ngân sách ε, hoặc chạy Athena rồi mới bị từ chối | `privacy_ledger` trừ ngân sách bằng cập nhật có điều kiện `spent + ε ≤ budget` **trước** khi chạy truy vấn |
| `lock:fill:{cache_key}` | Chỉ một request nạp lại cache khi hết hạn (single-flight); request khác đợi ngắn hoặc nhận bản cũ đánh dấu `stale` | 30 s | N request chạy N truy vấn Athena/MongoDB giống nhau | Không cần (chỉ là cache) |
| `lock:replay:{org}` | Một phiên `ropctl replay` mỗi đơn vị | 5 phút, heartbeat | Bộ đếm trực tiếp bị cộng đôi | Không cần (dữ liệu mô phỏng) |

**Chi phí lệnh:** lấy + nhả khoảng 2 lệnh; job Spark 20 phút có heartbeat 3 phút một lần thêm khoảng 7 lệnh → không đáng kể so với hạn mức 500 nghìn lệnh/tháng. Mỗi lần lấy, chờ, nhả, mất khóa ghi metric CloudWatch.

**Prototype cục bộ:** cùng mã trên container `redis:7`; có thêm bài kiểm thử ép khóa hết hạn giữa chừng (tạm dừng tiến trình giữ khóa lâu hơn TTL) để chứng minh fencing chặn được lần ghi cũ.

### 6.15. Tính năng mở rộng

Năm tính năng dưới đây dựa trên những gì đã có (dump MongoDB, phân quyền nhị phân, Redis, pipeline Spark, R) và mỗi tính năng có thí nghiệm riêng (E13–E17, §7.1).

#### 6.15.1. Phát lại lượt khám theo thời gian thực và phát hiện drift trực tuyến

**Ý tưởng:** 5 bộ dữ liệu đóng vai 5 bệnh viện đang gửi ảnh lên cùng lúc. Công cụ `ropctl replay` đọc danh sách lượt khám theo thứ tự thời gian và tải ảnh vào `landing/` với hệ số tua (ví dụ 1 ngày thật = 1 phút). Ảnh đi qua đúng luồng thật: S3 → SQS → Lambda ingest → MongoDB → Lambda inference.

- **Trục thời gian:** ngày khám trong dump (thật nếu nguồn có, giả lập nếu không, đánh dấu `simulated`); Ostrava dùng tuổi sau kinh kỳ cuối (PMA) thật của từng lượt.
- **Dashboard trực tiếp:** bộ đếm theo đơn vị và theo phút trong Redis (`live:{org}:{phút}`: số ảnh, số ca ROP dự đoán, độ dài hàng đợi, độ trễ, chi phí ước tính cộng dồn). Web đọc mỗi vài giây, không quét MongoDB.
- **Kịch bản sự cố có chủ đích:** giữa chừng, một "bệnh viện" đổi máy chụp: luồng ảnh RetCam chuyển sang ảnh Forus Neo của HVDROPDB tại thời điểm biết trước. Thêm kịch bản ảnh tối, ảnh mờ (làm hỏng nhân tạo, đánh dấu rõ).
- **Drift trực tuyến** (bổ sung cho `J9_drift` chạy theo ngày):
  - Lambda inference cập nhật histogram đặc trưng QC (độ sáng, độ nét, độ phân giải) và độ tin cậy dự đoán theo đơn vị, theo cửa sổ 100 ảnh, giữ trong Redis.
  - So với phân bố tập huấn luyện bằng PSI. Vượt ngưỡng ở 2 cửa sổ liên tiếp thì gửi SNS, gắn cờ trên dashboard và trên các dự đoán liên quan.
- **Giới hạn chi phí:** một lần phát lại đầy đủ có suy luận cho cả 10.958 ảnh tốn khoảng 165 nghìn GB-giây Lambda (khoảng 40% hạn mức miễn phí tháng). Mặc định chạy suy luận trên mẫu 20%; phát lại đầy đủ tối đa 1 lần mỗi tháng.

#### 6.15.2. Thẻ sức khỏe bộ dữ liệu

**Ý tưởng:** job `J11_health` sinh cho mỗi bộ dữ liệu công khai một báo cáo tự động, theo tinh thần *datasheets for datasets*, cập nhật theo `data_version`.

**Nội dung thẻ:**
- **Quy mô thật vs công bố:** số ảnh, bệnh nhân, nhãn trong tệp tải về so với bài báo gốc. Số công bố nhập tay vào bảng `ref.published_counts`, kèm trích dẫn.
- **Trùng lặp:** trùng trong bộ, trùng với bộ khác, trùng mang nhãn mâu thuẫn, trùng giữa các ID bệnh nhân khác nhau.
- **Nhãn:** mã mà thẻ dữ liệu không ghi nghĩa, phân bố nhãn, nhóm quá nhỏ.
- **Metadata:** giá trị ngoài khoảng hợp lý, thiếu, mâu thuẫn giữa tên tệp và bảng.
- **Chất lượng ảnh** theo thiết bị.
- **Thông tin định danh gián tiếp:** EXIF, chữ in đè.
- **Nguy cơ rò rỉ:**
  - Mô phỏng 100 lần chia ngẫu nhiên theo ảnh (cách nhiều bài báo dùng).
  - Đếm tỉ lệ ảnh test có bệnh nhân hoặc ảnh trùng nằm trong train.
  - Kết hợp E11 để ra mức AUC bị thổi phồng.

**Đầu ra:** HTML/PDF từ R/Quarto, kèm điểm tổng hợp theo từng nhóm tiêu chí (không gộp thành một con số duy nhất). Trước khi công bố danh sách lỗi, **liên hệ tác giả bộ dữ liệu**; lời văn trung tính, nêu cách tái hiện.

#### 6.15.3. Thống kê chung giữa các đơn vị có bảo vệ riêng tư

**Ý tưởng:** các bệnh viện muốn nghiên cứu chung nhưng không được chia sẻ bản ghi. Hệ thống cho phép truy vấn **số liệu gộp** trên nhiều đơn vị mà không lộ bản ghi gốc của từng nơi.

- **Đồng ý của đơn vị:** chỉ đơn vị có `organizations.share_aggregate = true` mới được tính vào.
- **Quyền mới** `CROSS_ORG_AGGREGATE` (bit 23):
  - Chỉ quản trị hệ thống cấp, có audit, áp nguyên tắc hai người.
  - Không thuộc `ORG_GRANTABLE`.
  - Không cho xem ảnh hay bản ghi.
- **Chỉ truy vấn theo mẫu có sẵn**, không cho SQL tự do. Ví dụ: tỉ lệ ROP theo nhóm tuổi thai × nhóm cân nặng; phân bố giai đoạn theo thiết bị; số ca theo tháng. API gọi truy vấn Athena đã lưu trên `gold`, sau đó hậu xử lý:
  - **Ẩn ô nhỏ:** ô có dưới k = 5 bệnh nhân bị ẩn.
  - **Thêm nhiễu Laplace** (differential privacy) vào số đếm, với ε mỗi truy vấn từ 0,1 đến 1.
  - **Ngân sách riêng tư:** mỗi người dùng có tổng ε mỗi tháng, ghi trong collection `privacy_ledger`; hết ngân sách thì từ chối. Ngân sách bị trừ bằng cập nhật có điều kiện **trước** khi chạy truy vấn, và mỗi người chỉ có một truy vấn chạy cùng lúc (khóa `lock:eps:{user_id}`, §6.14.1), nên gửi song song không vượt được ngân sách.
- **Kiểm thử tấn công:** thử tấn công hiệu số (hai truy vấn chỉ khác một bệnh nhân) và truy vấn lặp để trung bình hóa nhiễu; cơ chế phải chặn hoặc giới hạn được.
- **Phạm vi:** dùng thư viện có kiểm chứng (ví dụ OpenDP) thay vì tự viết cơ chế nhiễu. Đây là minh họa kỹ thuật trên dữ liệu công khai, không phải tuyên bố đạt chuẩn pháp lý.

#### 6.15.4. Tìm ca tương tự

**Ý tưởng:** bác sĩ chọn một ảnh và nhận 10 ảnh giống nhất trên toàn bộ dữ liệu được phép xem, kèm nhãn, nguồn, thiết bị. Dùng để tham khảo và để rà ảnh trùng.

- **Embedding:** backbone đóng băng (Colab, §6.7), 512 chiều.
- **Lưu trữ:** collection riêng `image_vectors` (`_id = image_id`, `org_id`, `source`, `status`, nhãn tóm tắt, `backbone_version`, `vec` dạng BSON vector float32). Khoảng 2 KB/ảnh → khoảng 25 MB cho 11 nghìn ảnh. Đây là **ngoại lệ có giới hạn** của nguyên tắc "embedding không lưu ở Mongo" (§6.4): chỉ một vector cho mỗi ảnh, bản đầy đủ vẫn ở `silver.embeddings`.
- **Tìm kiếm:** Atlas Vector Search trên M0. Dùng 1 trong 3 index tìm kiếm M0 cho phép, có `filter` theo `org_id`/`status` để **lọc theo quyền ngay trong truy vấn**. Người không có `IMAGE_VIEW` ở đơn vị khác chỉ thấy nhãn và số lượng, không thấy ảnh.
- **Phương án dự phòng:** index FAISS (tệp khoảng 25 MB trên S3) nạp vào `/tmp` của Lambda, nếu M0 không đủ.
- **Dùng thêm cho J4:** sinh ứng viên trùng gần đúng thay cho pHash, so sánh trong E2.

#### 6.15.5. Dòng thời gian bệnh nhân

**Ý tưởng:** trang web hiển thị mọi lượt khám của một bệnh nhân theo trục PMA: ảnh hai mắt, nhãn, dự đoán, độ tin cậy. Đánh dấu thời điểm xuất hiện ROP, điều trị, thoái triển.

- **Dữ liệu:** chủ yếu Ostrava (188 bệnh nhân, nhiều lượt khám, có PMA thật); Shenzhen và ROP-VL nếu có bệnh nhân khám nhiều lần.
- **Truy vấn:** Q6 (§6.11, Window `lag` theo `patient_key`).
- **Thống kê R** (A8, §6.13): mô tả thời điểm ROP xuất hiện theo PMA; đường Kaplan–Meier theo nhóm tuổi thai. Chỉ 18 bệnh nhân Ostrava có ROP, nên **chỉ mô tả, không kiểm định**, báo cáo khoảng tin cậy rộng.
- **Tính nhất quán của dự đoán:** cảnh báo khi mô hình dự đoán giai đoạn giảm vô lý giữa hai lượt khám liên tiếp mà không có điều trị. Đây vừa là kiểm tra mô hình, vừa là kiểm tra nhãn.

---

## 7. Thực nghiệm

### 7.1. Đánh giá hệ thống (trọng tâm)

| # | Thí nghiệm | Chỉ số | RQ |
|---|---|---|---|
| E1 | Thu nhận & đồng bộ | ảnh/phút, độ trễ landing → MongoDB, tỉ lệ lỗi, idempotency khi nạp lại; độ trễ và thông lượng đồng bộ MongoDB → Iceberg qua Spark Connector (toàn phần vs tăng dần), số kết nối/thao tác đỉnh so với giới hạn M0 | O2 |
| E2 | Tích hợp & chất lượng | % hợp nhất nhãn, số ảnh QC kém, số cặp trùng trong/giữa nguồn theo từng tầng (SHA256, pHash, embedding), số rò rỉ bị chặn; độ chính xác dedup trên mẫu gán tay | RQ1 |
| E3 | Mở rộng | Thời gian, vCPU-giờ, chi phí của J3–J8 ở 1×/10×/50× dữ liệu (nhân bản tổng hợp, đánh dấu rõ chỉ dùng đo hiệu năng) trên: Pandas, DuckDB, Polars (1 tiến trình), Spark EC2 1 nút, Glue jobs 2/4/8 worker; speedup và điểm hòa vốn | RQ2 |
| E4 | Định dạng huấn luyện | ảnh/giây, % GPU rảnh, số request S3, thời gian đồng bộ: JPEG lẻ vs WebDataset vs Parquet-bytes | RQ3 |
| E5 | Truy vấn | Byte quét, thời gian Athena: Iceberg phân vùng vs Parquet không phân vùng vs CSV; ảnh hưởng compaction | O1 |
| E6 | Tái lập | Dựng lại `data_version` 3 lần → cùng checksum; time travel đọc lại tag cũ sau khi thêm nguồn mới; so chi phí lưu trữ tag Iceberg vs sao chép manifest | RQ5 |
| E7 | Phục vụ | p50/p95 cold/warm, thông lượng khi đẩy 100/1.000 ảnh, chi phí/1.000 ảnh; FP32 vs INT8; so với ước tính GPU theo bảng giá | RQ4 |
| E8 | Độ bền | Ảnh hỏng, Lambda chết giữa chừng, Colab mất phiên, job Spark lỗi giữa chừng → không mất/không trùng dữ liệu (nhờ ACID + idempotent) | O3 |
| E9 | Chi phí | Chi phí thực tế theo dịch vụ/tháng (Cost Explorer, theo tag) | O8 |
| E10 | Truy vấn MongoDB bằng PySpark | Thời gian và số document kéo về của Q1–Q10: đẩy `$match/$project` xuống Mongo vs lọc trong Spark; đọc trực tiếp Atlas M0 vs đọc bản Parquet/Iceberg đã đồng bộ; ở 1×/10× số document | O10 |
| E11 | Ảnh hưởng của sửa dữ liệu | Cùng mô hình, cùng cấu hình, huấn luyện/đánh giá trên 3 phiên bản dữ liệu: (a) gộp thô, chia ngẫu nhiên theo ảnh; (b) đã khử trùng, chia theo bệnh nhân; (c) đã sửa đủ theo §6.12. Đo chênh lệch AUC và số ảnh rò rỉ giữa train/test | RQ7 |
| E12 | Cache Redis | p50/p95 của `GET /jobs/{id}`, kết quả theo ảnh, danh sách ca, dashboard: có/không cache; tỉ lệ cache hit; số thao tác trên M0 giảm được; số lệnh Redis so với hạn mức miễn phí; độ trễ thu hồi quyền (từ lúc đổi quyền đến khi request bị chặn); hành vi khi Redis không truy cập được | R9 |
| E13 | Phát lại thời gian thực | Thông lượng (ảnh/phút), độ trễ đầu-cuối p50/p95 từ lúc tải ảnh đến lúc có kết quả, độ sâu hàng đợi, lỗi, chi phí/1.000 lượt khám ở hệ số tua 100×/1.000×/5.000×; điểm bắt đầu nghẽn (Lambda concurrency, giới hạn M0, hạn mức Redis) | RQ8 |
| E14 | Drift trực tuyến | Số ảnh từ lúc đổi máy đến lúc cảnh báo; tỉ lệ báo nhầm trên các lần phát lại không có sự cố; so PSI với KS và MMD; so với `J9_drift` theo ngày | RQ8 |
| E15 | Thẻ sức khỏe | Số lỗi theo loại và theo bộ; tỉ lệ ảnh test bị rò rỉ khi chia theo ảnh (100 lần mô phỏng); chênh lệch số thật vs công bố; kết hợp E11 để ra mức AUC bị thổi phồng theo từng bộ | RQ1, RQ7 |
| E16 | Tìm ca tương tự | Recall@10 của Atlas Vector Search so với tìm chính xác (brute force); p95; precision/recall khi dùng để tìm ảnh trùng (so với E2); tỉ lệ 10 ảnh lân cận cùng nhãn; Atlas M0 vs FAISS trên Lambda | O16 |
| E17 | Thống kê có bảo vệ riêng tư | Sai số tương đối và tỉ lệ ô bị ẩn theo ε và k; số truy vấn trước khi hết ngân sách; kết quả các phép tấn công hiệu số và trung bình hóa | RQ9 |
| E18 | Khóa phân tán | Bắn đồng thời 10/50/200 request hoặc lần chạy vào 5 tình huống ở §6.14.1; so (a) không khóa, (b) lease MongoDB `ops.locks`, (c) khóa Redis + fencing. Đo: số lần làm trùng, số truy vấn Athena và GB quét khi key cache hết hạn, số lần vượt ngân sách ε (phải bằng 0), số mô hình active (phải bằng 1), p50/p95 thời gian lấy khóa, số lệnh Redis; tiêm lỗi: tiến trình giữ khóa bị treo quá TTL, Redis mất kết nối giữa chừng | RQ10, R10 |
| E19 | Có vs không có pipeline | Cùng bộ câu hỏi (Q1–Q5 và 5 truy vấn dashboard) chạy theo 2 cách: **(A) không pipeline** — đọc thẳng tệp gốc 5 bộ (CSV/XLSX nhãn + thư mục ảnh), gộp bằng Pandas, không khử trùng, không hợp nhất nhãn, không sửa, không phân vùng; **(B) có pipeline** — MongoDB đã sửa (§6.11) và Iceberg silver/gold qua Spark/Athena. Đo **độ đúng** (sai số tương đối so với `ref.query_answers`: số ảnh, số bệnh nhân, phân bố nhãn, số cặp trùng/mâu thuẫn), **thời gian** (p50/p95, ≥ 5 lần), byte quét / số bản ghi đọc, chi phí; ở 1×/10× dữ liệu; hệ quả cuối là chênh lệch AUC của E11 (a) vs (c) | RQ11 |

### 7.2. Đánh giá mô hình (thứ yếu)

4 mô hình đơn + 3 kiểu ensemble; AUC-ROC (CI bootstrap 95%), F1, sensitivity, specificity, ECE, kappa khi có nhãn giai đoạn; trong phân phối và **leave-one-dataset-out**; DeLong khi so hai mô hình; Grad-CAM đánh giá định tính, không tuyên bố giá trị lâm sàng. Phân tích thống kê chạy bằng R (§6.13, A6).

### 7.3. So sánh với các phương án khác

Mỗi thành phần chính được đánh giá **so với ít nhất một cách làm khác**, trên cùng dữ liệu, cùng máy, cùng câu hỏi:

| Thành phần | Phương án của đề tài | So với | Đo | Thí nghiệm |
|---|---|---|---|---|
| Engine xử lý | PySpark (1 nút, Glue jobs) | Pandas; DuckDB; Polars (một tiến trình) | Thời gian, bộ nhớ đỉnh, chi phí theo kích thước dữ liệu; điểm mà một tiến trình hết bộ nhớ hoặc chậm hơn Spark | E3 |
| Kho vận hành | MongoDB (document + index + `$jsonSchema`) | Đọc thẳng bảng Parquet/Iceberg qua Athena hoặc DuckDB | Độ trễ tra cứu một ảnh/một ca (web); độ trễ truy vấn tổng hợp (dashboard) | E10 |
| Đồng bộ vận hành → phân tích | Đọc tăng dần theo `updated_at` | Đọc toàn phần mỗi lần | Thời gian, số document đọc, số thao tác trên M0 | E1 |
| Khử trùng lặp | SHA256 → lọc ứng viên → tương quan mạch máu / embedding | Chỉ SHA256; chỉ dHash/pHash (cách phổ biến) | Precision, recall trên tập chuẩn (22 cặp Shenzhen ↔ ROP-VL đã biết + mẫu gán tay), thời gian | E2 |
| Phiên bản dữ liệu | Iceberg tag/snapshot | DVC; sao chép manifest | Độ chính xác tái lập, dung lượng, thời gian tạo phiên bản | E6 |
| Định dạng huấn luyện | WebDataset | JPEG lẻ; Parquet-bytes | ảnh/giây, % GPU rảnh, số request S3 | E4 |
| Phục vụ mô hình | Lambda CPU + ONNX (FP32/INT8) | Ước tính endpoint GPU (SageMaker) theo bảng giá; PyTorch CPU | p50/p95, chi phí/1.000 ảnh | E7 |
| Cache | Upstash Redis cache-aside | Không cache (đọc thẳng MongoDB M0); cache trong `/tmp` của từng Lambda | Độ trễ, hit rate, thao tác M0, độ trễ thu hồi quyền | E12 |
| Chống làm trùng khi chạy đồng thời | Khóa Redis + fencing token ở MongoDB | Không khóa (chỉ dựa idempotency); lease trong MongoDB `ops.locks` | Việc làm trùng, chi phí Athena thừa, vi phạm tính đúng, độ trễ lấy khóa, tải lên M0 | E18 |
| Phát hiện drift | Trực tuyến theo cửa sổ 100 ảnh trong Lambda | Batch hằng ngày (`J9_drift`) | Độ trễ phát hiện, báo nhầm | E14 |
| Tìm ảnh tương tự | Atlas Vector Search có lọc theo quyền | FAISS trên Lambda; brute force | Recall@10, độ trễ, chi phí | E16 |
| Thống kê chung | Mẫu truy vấn + ẩn ô nhỏ + nhiễu DP | Chỉ ẩn ô nhỏ; trả số chính xác | Sai số, khả năng chống tấn công | E17 |
| Trả lời truy vấn phân tích | Qua pipeline (MongoDB đã sửa + Iceberg phân vùng) | Đọc thẳng tệp gốc gộp thô | Độ đúng so với đáp án chuẩn, thời gian, byte quét, chi phí | E19 |
| Quy trình dữ liệu | Gộp + sửa có kiểm chứng (§6.12) | Gộp thô; chỉ dùng một bộ dữ liệu | Chỉ số mô hình và mức rò rỉ | E11 |
| Mô hình | Ensemble 4 CNN | Từng CNN đơn | AUC, F1, ECE (§7.2) | — |
| Chi phí kiến trúc | Serverless trong Free Tier | Kiến trúc tham chiếu (SageMaker + HealthImaging + EMR cluster), ước tính theo bảng giá | Chi phí/tháng ở cùng khối lượng | E9 |

**Đối chiếu với nghiên cứu đã công bố:** so số đếm thật của từng bộ dữ liệu với số trong bài báo gốc (ví dụ FARFUM-RoP: bài báo 2.085/915, tệp thật 1.533; Ostrava: thẻ Kaggle định nghĩa mã DG 0–12 nhưng dữ liệu có mã 13), và so cách chia tập của đề tài với cách chia trong các bài dùng cùng bộ dữ liệu (nếu bài chia theo ảnh, nêu rõ nguy cơ rò rỉ mà E11 đo được).

### 7.4. Thực nghiệm và kết quả

**Quy trình chung:**
- **Ghi đủ bối cảnh mỗi lần chạy** vào `ops.pipeline_runs` hoặc tệp kết quả của thí nghiệm: `data_version`, `code_commit`, engine, cấu hình máy, thời gian, số dòng vào/ra, vCPU-giờ. **Hiện chưa làm đủ:** E3, E10, E19 ghi engine, cỡ dữ liệu, máy, thời gian và số dòng ra, nhưng thiếu `code_commit`, `data_version` và vCPU-giờ; phần lớn tệp kết quả khác còn thiếu nhiều hơn.
- **Số đo hiệu năng** lặp ≥ 5 lần, báo trung vị kèm khoảng thấp nhất – cao nhất. E3, E10, E19 bỏ lần chạy đầu (khởi động). Chỗ nào chưa đủ 5 lần thì ghi rõ.
- **Dữ liệu nhân bản** (10× cho E3, E10; 100× cho E5; dự kiến 50× cho E3) sinh tổng hợp từ dữ liệu thật và **chỉ dùng đo hiệu năng**, không dùng huấn luyện hay thống kê.
- **Bảng kết quả đầy đủ** (147 dòng, kèm mẫu, khoảng, nơi đo và tệp nguồn) sinh tự động bằng `experiments/results_table.py`. Các bảng dưới đây chỉ tóm tắt; `experiments/README.md` ghi cách đo, giới hạn và các kết quả phụ của từng thí nghiệm.

#### 7.4.1. Khảo sát dữ liệu và prototype (21–22/12/2026)

| Hạng mục | Kết quả |
|---|---|
| Thu thập | Đã tải và kiểm tra 5/5 bộ chính: Ostrava, Shenzhen, FARFUM-RoP, ROP-VL, HVDROPDB. Tải tự động chỉ được với Mendeley; Figshare và Kaggle phải tải bằng trình duyệt → `ropctl ingest` cần chế độ "tệp đã tải tay" |
| Quy mô | 11.141 tệp → **10.958 ảnh khác nhau** (SHA256) → 10.820 dùng được sau cách ly trong dump mẫu (138 ảnh), 10.812 sau khi chạy đủ 12 quy tắc sửa (146 ảnh); 2.710 lượt khám; dung lượng giữ lại ≈ 6,3 GB |
| Chất lượng dữ liệu | 24 ảnh trùng mâu thuẫn nhãn; 114 ảnh mang mã bệnh khác ROP mà thẻ dữ liệu không ghi nghĩa (DG13); 22 ảnh trùng giữa Shenzhen ↔ ROP-VL (4 cặp khác nhãn); metadata ngoài khoảng ở 4 bệnh nhân; EXIF chứa ngày khám/serial máy ở 2.507 ảnh (chi tiết §6.12) |
| Khử trùng lặp | dHash/tương quan ảnh thu nhỏ cho rất nhiều cặp trùng giả giữa các ảnh đáy mắt; tương quan chi tiết mạch máu vùng trung tâm tách rõ cặp trùng (≥ 0,82) và không trùng (≤ 0,3) → cơ sở cho thiết kế `J4_dedup` và tập chuẩn của E2 |
| Phân bố nhãn | Ostrava có 6.004 ảnh nhưng chỉ 18 bệnh nhân ROP; AP-ROP chỉ 1 bệnh nhân → số ảnh lớn không đồng nghĩa với đa dạng; ảnh hưởng tới A2, A6 và chia tập |
| MongoDB | Dump mẫu 13 collection (≈ 24 MB, < 5% giới hạn M0) qua toàn bộ kiểm tra validator, tham chiếu chéo, phân quyền. Sau đó đã nạp lên Atlas M0, đủ 10.958 bản ghi ảnh |
| Prototype cục bộ (22/12/2026) | MongoDB → PySpark → R → API chạy trong Docker. Q1–Q10 đúng 34/34 mục so với `ref.query_answers`; 12/12 quy tắc sửa đúng data contract (10.958 → 10.812 ảnh dùng được); báo cáo R A1–A5; API 16/16 test, vẫn trả đúng khi tắt Redis |

#### 7.4.2. Kết quả thí nghiệm (đến 26/12/2026)

"Máy" là một máy cá nhân, MongoDB và Redis chạy cùng máy, nên chưa có độ trễ mạng tới Atlas và Upstash.

| Thí nghiệm | Nơi đo | Kết quả chính | Đọc kết quả |
|---|---|---|---|
| E1 Thu nhận | AWS | 893 ảnh/phút (824–994, 7 đợt 1.500 ảnh); độ trễ S3 → MongoDB p50 14,8 giây, p95 41,1 giây; 0 tin lỗi trên 11.141 tệp | Nạp lại không sinh bản ghi trùng. Đây là cập nhật bản ghi có sẵn, không phải chèn mới; độ trễ chỉ tính trên ảnh Ostrava và chưa gồm bước ghi cuối |
| E2 Khử trùng | Máy | 22 cặp trùng giữa Shenzhen và ROP-VL: SHA256 tìm được 0; dHash precision 0,429, recall 0,955; J4 cả hai bằng 1. Mẫu phân tầng 200 cặp ứng viên có người gán hoặc duyệt nhãn: J4 precision 0,833, recall 1 | J4 hơn SHA256 về recall. Đáp án 22 cặp cũng đến từ một phép đo mạch máu nên chưa phải kiểm chứng độc lập; 10 cặp J4 nhầm đều là khung hình liên tiếp của cùng một lượt khám |
| E3 Engine | Máy | QC tổng hợp + Q2 ở 10×: Polars 0,043 giây, Pandas 0,107, DuckDB 0,386, Spark một nút 0,679 | Ở 1× và 10×, Spark chậm nhất; **chưa thấy điểm hòa vốn** |
| E4 Định dạng huấn luyện | Colab | PNG: tệp lẻ 106 ảnh/giây, tar 119, Parquet 116. JPEG: 222, 254, 277. Một lượt đọc PNG cần 10.164 request S3 với tệp lẻ, 190 với tar (tính). GPU rảnh khi huấn luyện MobileNetV3-Large (3 lần đo): 34–41% với PNG, 3–9% với JPEG | JPEG nhanh hơn hẳn nhưng mất thông tin nên giữ PNG trong tar; lợi chính của tar là ít request. DenseNet-121 không bị ảnh hưởng vì chậm hơn mọi cách nạp. Đọc từ đĩa máy ảo, một phiên |
| E5 Cách lưu bảng | Máy | Phải đọc ở 100× (tính): câu đếm 507 MB với CSV, 0,47 với Parquet; lấy mọi cột của một nguồn 507 với CSV, 104 với CSV nén, 132 với Parquet, 3,72 với Iceberg chia theo nguồn. Ở 1×, gộp 499 tệp vụn còn 5: 0,596 → 0,112 giây | Định dạng cột có lợi khi chỉ cần vài cột; lấy mọi cột thì lợi đến từ phân vùng. Ở cỡ thật, bảng chỉ vài MB nên cách lưu chưa làm tiền quét khác nhau, tệp vụn mới là vấn đề |
| E6 Tái lập | Máy | Ba lần dựng từ đầu cho cùng một checksum trên 8.003 ảnh | Đạt, trên cùng một máy và cùng phiên bản thư viện |
| E7 Suy luận | AWS | DenseNet-121 p50 552 ms, p95 1.031 ms (1 đợt 100 ảnh); khởi động nguội 2,28 giây (5 lần), riêng lần gọi đầu sau khi deploy 15,3 giây (1 lần); 231 ảnh/phút với 3 lời gọi cùng lúc (**1 lần đo**); 0,029 USD cho 1.000 ảnh | Gọi thẳng hàm, chi phí chỉ gồm Lambda theo giá niêm yết. Theo bảng giá, dưới khoảng 27.600 ảnh/giờ thì rẻ hơn một endpoint GPU, nhưng mới đo tới khoảng 13.900 ảnh/giờ. INT8 không đạt tiêu chí đặt trước ở cả bốn mô hình nên dùng FP32 |
| E8 Độ bền | Máy | Giết hàm Lambda giữa chừng (104 lần thử), giết Spark J1 (9 lần thử), 12 phiên huấn luyện bị ngắt 36 lần: không mất, không trùng. Nối thêm Parquet: 6/9 lần có dòng trùng | Đạt trên máy, nhờ các lệnh ghi kết quả lặp lại được (theo khóa cố định ở MongoDB, `MERGE` ở Iceberg) và huấn luyện chạy tiếp từ checkpoint. Dữ liệu tổng hợp, SQS và S3 là bản thay thế, phiên huấn luyện là mạng nhỏ trên CPU, không phải Colab. Bộ đếm trực tiếp trên Redis đếm thiếu ở 28/44 lần, số đúng vẫn ở MongoDB. JPEG và TIFF hỏng ở giữa vẫn được nhận |
| E10 PySpark đọc MongoDB | Máy | Ở 10×, đếm theo nguồn × nhãn: đẩy lọc xuống MongoDB 1,43 giây, lọc trong Spark 2,12, Parquet đã đồng bộ 0,294. Chỉ lấy hai nguồn: 0,206, 0,237 và 0,379 | Truy vấn quét gần hết collection nên đọc bản đã đồng bộ. Truy vấn chọn lọc thì đọc thẳng MongoDB nhanh hơn Parquet, còn đẩy lọc và lọc trong Spark chưa khác nhau rõ; ở 1× cả ba cách cũng vậy. Mới đo 3 truy vấn |
| E11 Sửa dữ liệu | Máy | Gộp thô, chia theo ảnh so với sửa đủ: ảnh test có ảnh cùng nhóm trong train 89,3% và 0%; AUC hồi quy logistic 0,961 và 0,926, thổi phồng 0,035 (CI 95%: 0,017–0,049); 5-NN 0,959 và 0,805, thổi phồng 0,154 (0,085–0,202) | Gần như toàn bộ mức thổi phồng do **chia theo ảnh**; chưa thấy tác dụng riêng của các bước sửa khác. Đặc trưng cố định, chưa phải CNN tinh chỉnh |
| E12 Cache Redis | Máy | p50 có và không cache: dashboard 3,32 và 20,2 ms, danh sách ca 4,02 và 7,05 ms. Một phiên giả lập (**1 lần mỗi cấu hình**): 356 lệnh MongoDB khi có cache, 2.046 khi không. 0/1.007 request lọt sau khi thu hồi quyền; Redis bị ngắt thì không yêu cầu nào lỗi | Cache đáng nhất ở dashboard; lợi ích chính là bớt lệnh MongoDB. Mỗi yêu cầu tốn 4–5 lệnh Redis, cao hơn mức 2 lệnh dự tính |
| E14 Drift trực tuyến | Máy | Cửa sổ 100 ảnh, luồng RetCam 3 của Ostrava: đổi máy chụp được báo ở mọi lần, sau trung vị 152–155 ảnh; tối 20% bắt được 93,3%, mờ nhẹ 40,1%. Ngưỡng PSI 0,2 báo nhầm gần như mọi lần; ngưỡng hiệu chỉnh theo từng nguồn báo nhầm 0% ở RetCam 3, 3,6% ở Phoenix ICON, 7,1% ở cả ba máy; riêng luồng Phoenix ICON chỉ gồm ảnh test thì báo nhầm **50%** số lần | Phải hiệu chỉnh ngưỡng theo nguồn, và mức báo nhầm chưa chắc giữ được với bệnh nhân mới. Mô phỏng với lượt khám xếp ngẫu nhiên; ROP-VL theo đúng ngày khám thì mốc cùng kiểu báo nhầm ở mọi cửa sổ, phải lấy mốc mới hơn và bỏ cỡ ảnh. So với KS, MMD và kiểm theo ngày, mọi cách đều thấy đổi máy, không cách nào tốt nhất ở mọi sự cố |
| E15 Thẻ sức khỏe | Máy | Chia ngẫu nhiên theo ảnh 8:1:1, 100 lần, ảnh test có bệnh nhân nằm trong train: Ostrava 100%, FARFUM 100%, Shenzhen 77,1% (95% các lần chia trong 70,2–85,3%), ROP-VL 66,1% (60,4–71,5%). Bốn trong năm bộ có tệp trùng nhau hoàn toàn mà khác nhãn: Ostrava 38 tệp, Shenzhen 6, HVDROPDB 4, ROP-VL 2 | Mọi bộ có mã bệnh nhân đều phải chia theo bệnh nhân. HVDROPDB không có mã bệnh nhân nên không đánh giá được. Đủ các mục ở thẻ sức khỏe từng bộ (`reports/health_card.qmd`) |
| E16 Ca tương tự | Máy | Cách đang dùng (tính chính xác) p50 175 ms, p95 230 ms ở đơn vị lớn nhất. FAISS: HNSW recall@10 thấp nhất 0,9997, IVF dò 8 cụm 0,938. Ảnh lân cận cùng nhãn: **không đạt** luật đặt ra, ở Ostrava chỉ hơn mức ngẫu nhiên 7 ± 18 điểm % với ảnh có ROP | Ở cỡ hiện tại, với MongoDB cùng máy, chưa cần tìm gần đúng. Danh sách để xem ảnh giống, không để đoán nhãn |
| E17 Riêng tư | Máy | Sai số tương đối của các ô được hiện, trung vị / p90, ở ε mặc định: ROP theo tuổi thai × cân nặng (0,5) 1,8% / 8,8%; giai đoạn × máy chụp (0,3) 2,5% / 14,5%; bệnh nhân theo tháng (0,5) 5,6% / 19,2%. 98,5–99,0% bệnh nhân nằm trong ô được hiện | Xu hướng tuổi thai thấp → tỉ lệ ROP cao được giữ. Ở bảng ROP, 19% số ô có từ 5 người trở lên cũng bị ẩn. Mỗi tháng thêm một bản thì lộ dần theo thời gian |
| E18 Khóa phân tán | Máy | Gọi đồng thời, không khóa, kiểm rồi ghi: sai 45/45; ghi có điều kiện: 0/45 dù không khóa. Giữ khóa bị treo quá hạn, ép đúng thứ tự xấu nhất: kiểm rồi ghi sai 60/60 với cả lease MongoDB và khóa Redis, ghi có điều kiện 0/60 | **Tính đúng đến từ ghi có điều kiện, không từ khóa.** Khóa chỉ tránh làm thừa, và lease MongoDB làm việc này tốt như Redis; Redis lấy khóa nhanh hơn khoảng 5 lần (p50 0,6 so với 3,0 ms). Với job đồng bộ, chỉ so fencing token thì vẫn sai 10/20 |
| E19 Có và không pipeline | Máy | 24 câu hỏi đếm: không pipeline sai 11, có pipeline sai 0. Thời gian 0,658 và 3,07 giây | Lợi ở **độ đúng**, không ở tốc độ: ví dụ đếm 11.141 thay vì 10.958 ảnh. Ở 1× không pipeline nhanh hơn khoảng 4,7 lần |
| Mô hình | Máy | DenseNet-121 trên tập test (1.088 ảnh): AUC 0,950 (CI 95%: 0,926–0,974), độ nhạy 0,851, độ đặc hiệu 0,942 ở ngưỡng 0,5. Shenzhen (743 ảnh): AUC 0,993. FARFUM (850 ảnh có ROP): **độ nhạy chỉ 0,653** (0,546–0,757). Bỏ hẳn một bộ khi huấn luyện rồi chấm chính bộ đó: AUC 0,943–0,965 | Ở mức ảnh, trung bình bốn mô hình đạt 0,956, chưa hơn đủ theo quy tắc đặt trước nên giữ một mô hình; ở mức bệnh nhân, trung bình hơn 0,024 khi lấy điểm cao nhất, cần kiểm lại trên dữ liệu mới. Ostrava trong test chỉ có 5 nhóm bệnh nhân dương; Shenzhen cùng bệnh viện với ROP-VL. Ngưỡng đặt ở bộ này không giữ được ở bộ khác. Không dùng để chẩn đoán |
| A1–A6, A8 | Máy | Báo cáo R/Quarto (§6.13) | A8 chỉ mô tả trên Ostrava |

#### 7.4.3. Phần chưa đo

| Thí nghiệm | Còn thiếu | Cách đọc khi có số |
|---|---|---|
| E9 | Toàn bộ: chi phí thật theo dịch vụ từ Cost Explorer | So với ngân sách §9.3 và ước tính kiến trúc tham chiếu |
| E13 | Toàn bộ lần chạy trên AWS ở hệ số tua 100×/1.000×/5.000×; script đo đã có | Tìm giới hạn đầu tiên bị chạm (Lambda, M0 hay Redis), đó là điểm cần nâng cấp khi lên quy mô thật |
| E1, E10 | Đồng bộ MongoDB → Iceberg và đọc trực tiếp Atlas M0, đủ số lần đo; số kết nối và thao tác đỉnh so với giới hạn M0; các truy vấn còn lại của Q1–Q10 theo ba cách đọc | Tăng dần phải giảm rõ số document kéo về; nếu không, xem lại index `updated_at` |
| E3, A7 | Mức 50× và Glue jobs 2/4/8 worker; vCPU-giờ và chi phí; phân tích hệ số mở rộng | Tìm kích thước mà Spark bắt đầu nhanh hoặc rẻ hơn một tiến trình. Có thể không có với dữ liệu cỡ này, và sẽ ghi đúng như vậy |
| E4 | Thời gian đồng bộ từ S3; ảnh hưởng của JPEG tới AUC | JPEG chỉ đáng dùng nếu AUC không giảm |
| E5 | Thời gian và số byte tính tiền thật trên Athena | So với số tính trên máy |
| E6 | Dựng lại trên máy khác hoặc phiên bản thư viện khác; đọc lại tag cũ sau khi thêm nguồn mới; chi phí lưu tag so với sao chép manifest và DVC | Đạt khi checksum không đổi và tag cũ đọc ra đúng dữ liệu cũ |
| E7 | Lặp thông lượng đủ 5 lần; đi qua hàng đợi; tốc độ trên GPU và PyTorch CPU | Số hiện có mới là một lần đo |
| E8 | Giết hàm thật trên AWS; hai lần giao tin chạy song song; phiên Colab thật với checkpoint trên Google Drive | Đạt khi không mất, không trùng |
| E11 | CNN tinh chỉnh trên GPU | Mức thổi phồng có thể khác, vì CNN có thể nhớ ảnh nhiều hơn |
| E12, E18 | Đo lại với Atlas, Upstash và Lambda; so với cache trong `/tmp` của từng Lambda; số byte Athena quét khi cache hết hạn | Kiểm xem kết luận còn đúng khi có độ trễ mạng |
| E14 | Chạy qua S3, Lambda, Redis; dữ liệu có ngày khám thật ngoài ROP-VL | Báo nhầm theo thứ tự thật là số quyết định |
| E16 | Atlas Vector Search, FAISS trên Lambda | Chỉ đáng dùng nếu recall@10 ≥ 0,95 so với tính chính xác |
| E17 | Chạy bảng thống kê qua Athena | Số đếm trước khi thêm nhiễu phải giống bản trên máy |
| E19 | Bản AWS và mức 10×; byte quét, chi phí | Tìm điểm mà cách có pipeline bắt đầu nhanh hơn |

---

---

## 8. Bảo mật và đạo đức dữ liệu

| Hạng mục | Biện pháp |
|---|---|
| Dữ liệu | Chỉ dữ liệu công khai đã khử định danh; tuân thủ license, trích dẫn từng bộ; bucket riêng tư |
| Mạng | Không có máy chủ AWS mở ra Internet; các dịch vụ AWS gọi nhau bằng IAM; Lambda không đặt trong VPC (nên không cần NAT để tới Atlas và Upstash) |
| MongoDB Atlas M0 | **Hạn chế đã biết:** M0 không hỗ trợ PrivateLink/VPC peering; Lambda có IP động, muốn IP cố định phải dùng NAT Gateway (tốn phí, trái R1) → phải mở allowlist rộng. Bù lại: TLS bắt buộc; **xác thực bằng AWS IAM, không có mật khẩu**: mỗi IAM role của thành phần là một database user (`MONGODB-AWS`), driver ký yêu cầu bằng credentials tạm của role nên không có bí mật nào để lộ hay xoay vòng; người ngoài biết địa chỉ cluster cũng không đăng nhập được nếu không có role. Quyền theo collection (privilege `role@rop_ops.<collection>`): ingest ghi `images`; inference ghi `jobs`, `predictions`, đọc `models`; API đọc `rop_ops`, ghi `jobs`, `cases`, `audit_logs`, `users` (đổi quyền), `support_grants`, `models` (kích hoạt), `privacy_ledger` (trừ ε); Spark đọc `rop_ops` (Q9 cần `users`, `roles`; email trong dữ liệu mẫu là giả), ghi `images`, `image_vectors`, `sync_state` (watermark, `last_fence`), `models` (bản candidate); `datasets`, `permissions`, `roles`, `organizations` chỉ quản trị ghi; quản trị (tạo collection, validator, index, nạp dữ liệu) dùng role của người làm dự án sau `aws login`, chỉ `dbAdmin` + `readWrite` trên `rop_ops`; R chỉ đọc bản Parquet xuất ra, không kết nối Mongo. Bật cảnh báo đăng nhập/hoạt động bất thường của Atlas. **Chỉ chấp nhận với dữ liệu công khai**; với dữ liệu bệnh nhân thật phải chuyển Atlas cụm trả phí có PrivateLink hoặc MongoDB tự quản trong VPC |
| Redis (Upstash) | Chỉ `rediss://` (TLS); mật khẩu trong SSM SecureString, xoay vòng định kỳ; token chỉ cho API Lambda và Lambda inference; mọi key có TTL và chứa `org_id`; không cache ảnh hay thông tin người dùng ngoài mask quyền. Cùng hạn chế như Atlas M0: truy cập qua Internet, chỉ chấp nhận với dữ liệu công khai |
| IAM | Mỗi thành phần một role tối thiểu quyền theo prefix S3/bảng; MFA root; không dùng root |
| Lakehouse | Quyền theo database Glue (bronze/silver/gold/ml); có thể bật Lake Formation nếu cần quyền theo cột |
| S3 | Block Public Access, SSE-S3, presigned URL ngắn hạn, CloudFront OAC |
| Colab | Key quyền hẹp, Colab Secrets, xoay vòng, CloudTrail |
| Kết quả | Mọi trang ghi "kết quả nghiên cứu, không dùng cho chẩn đoán" |

---

## 9. AWS Free Tier và kiểm soát chi phí

### 9.1. Lưu ý chính sách

Từ **15/07/2025**, tài khoản AWS mới dùng **gói Free có tín dụng (tối đa khoảng $200), thời hạn 6 tháng**, cộng các dịch vụ **luôn miễn phí** trong hạn mức; tài khoản tạo trước ngày này theo chế độ 12 tháng cũ. **Kiểm tra lại hạn mức trên trang Free Tier của tài khoản trước khi triển khai**; số dưới đây để lập kế hoạch.

### 9.2. Dịch vụ và mức dùng dự kiến

| Dịch vụ | Hạn mức miễn phí tham khảo | Dự kiến |
|---|---|---|
| S3 | 5 GB (tài khoản cũ) / trừ tín dụng (~$0.025/GB-tháng) | 30–80 GB → $1–2/tháng |
| Data transfer out | 100 GB/tháng | 20–60 GB (Colab tải shard) |
| MongoDB Atlas M0 (ngoài hóa đơn AWS) | 512 MB, miễn phí | 100–300 MB metadata |
| SSM Parameter Store (Standard) | Miễn phí | Lưu mật khẩu Redis và cấu hình (MongoDB dùng IAM, không có mật khẩu) |
| Upstash Redis (ngoài hóa đơn AWS) | Khoảng 500 nghìn lệnh/tháng, 256 MB, miễn phí | Dưới hạn mức; quá thì cache tự tắt |
| MongoDB Atlas M0 — Vector Search | Tối đa 3 index search/vector trên M0 | Dùng 1 index cho `image_vectors` (khoảng 25 MB) |
| Lambda | 1 triệu request + 400.000 GB-giây/tháng, luôn miễn phí | Trong hạn mức; một lần phát lại đầy đủ có suy luận ≈ 165 nghìn GB-giây → mặc định suy luận 20% mẫu (§6.15.1) |
| SQS / SNS | 1 triệu request / 1 triệu publish, luôn miễn phí | Trong hạn mức |
| Step Functions Standard | 4.000 transition/tháng, luôn miễn phí | Vài trăm |
| EventBridge Scheduler | 14 triệu lượt/tháng | Vài trăm |
| Glue Data Catalog | 1 triệu đối tượng + 1 triệu request | Trong hạn mức |
| Athena | Không miễn phí, ~$5/TB quét | Workgroup giới hạn 1 GB/truy vấn → vài cent |
| EC2 Free Tier eligible + EBS 30 GB | 750 giờ micro (cũ) / trừ tín dụng (mới) | 40–100 giờ/tháng |
| **AWS Glue jobs** | **Không miễn phí**, trả theo DPU-giờ (tính theo giây, tối thiểu 1 phút; khoảng $0,44/DPU-giờ theo trang giá, kiểm tra lại cho `ap-south-1`) | Chỉ thí nghiệm E3, trần **$10 tổng** |
| ECR | 500 MB (cũ) | 1–2 GB → < $0.2/tháng |
| API Gateway HTTP API, CloudFront, Cognito | Hạn mức miễn phí lớn | Trong hạn mức |
| CloudWatch | 5 GB log, 10 metric, 10 alarm | Trong hạn mức nếu đặt retention |
| Colab Pro (ngoài AWS) | Thuê bao tháng | 1–2 tháng |

### 9.3. Ngân sách

- AWS Budgets: **$10/tháng**, cảnh báo 50/80/100% thực tế và 100% dự báo; budget riêng **$10 tổng** cho Glue jobs; tag `project=rop-lake` cho mọi tài nguyên.
- Glue jobs: số worker cố định, `Timeout` mỗi job, mỗi lần chạy E3 ghi DPU-giờ vào `ops.pipeline_runs` để đối chiếu hóa đơn.

### 9.4. Không bật

NAT Gateway · ElastiCache · Elastic IP để không · VPC interface endpoint · EMR cluster · Glue Crawler · Glue job chạy theo lịch thường xuyên · SageMaker endpoint/Studio GPU · MWAA · Kinesis · MSK · OpenSearch · Redshift · QuickSight · DocumentDB · HealthImaging.

---

## 10. Kế hoạch (19 tuần dự kiến)

| Tuần | Công việc | Sản phẩm |
|---|---|---|
| 1 | Khảo sát bộ dữ liệu (license, nhãn, cấu trúc), tài khoản AWS, Budgets, CDK khung | Báo cáo khảo sát (**đã xong**); `cdk deploy` bucket + budgets + Glue databases |
| 1–2 | **Prototype cục bộ** (§6.12): docker compose MongoDB + Spark + R; nạp dump `seed/`; notebook PySpark Q1–Q10 (§6.11) | Dump mẫu (**đã xong**); prototype chạy được; kết quả Q1–Q10 trên dữ liệu thật |
| 2–3 | Thu nhận: `ropctl ingest`, S3→SQS→Lambda, MongoDB Atlas M0 (collection, validator, index, user theo thành phần), DLQ | ≥ 2 bộ dữ liệu ở landing/bronze + MongoDB |
| 4–5 | Spark + Iceberg trên EC2: J1–J3, Step Functions khung; quy tắc sửa dữ liệu `repair_rules` + test (§6.12) | `bronze.*`, `silver.images.qc`, `dq.repairs` |
| 6 | Colab: embedding hàng loạt; J4 dedup 3 tầng | Báo cáo trùng lặp trong/giữa nguồn |
| 7–8 | J5–J8: tiền xử lý, split theo nhóm, data contracts, shard, tag `data_version`; báo cáo R A1–A5 (§6.13) | `data_version` đầu tiên, test tái lập đạt; báo cáo thống kê dữ liệu |
| 9–10 | Colab: 4 mô hình + ensemble + ONNX + registry | Bảng chỉ số §7.2 |
| 11–12 | Phục vụ: image ECR, Lambda inference, SQS/SNS, API + Cognito, cache Redis (Upstash), khóa phân tán (§6.14.1), web | Demo end-to-end |
| 13 | Dashboard: Data Explorer, Lineage, Pipeline runs, Drift; J9, J10 | Web hoàn chỉnh |
| 14 | Thí nghiệm E1–E12 và so sánh §7.3 (E3 trên Glue jobs có trần chi phí); phân tích R A6–A7 | Số đo thực, bảng kết quả §7.4 |
| 15 | `ropctl replay`, bộ đếm trực tiếp trong Redis, dashboard trực tiếp, drift trực tuyến; thí nghiệm E13–E14 | Demo phát lại có sự cố đổi máy chụp |
| 16 | `J11_health` + báo cáo R cho 5 thẻ sức khỏe; `image_vectors` + Atlas Vector Search; E15–E16 | 5 thẻ sức khỏe; trang tìm ca tương tự |
| 17 | Thống kê chung có bảo vệ riêng tư (bit 23, `privacy_ledger`, OpenDP); dòng thời gian bệnh nhân + A8; E17; E18 khóa phân tán; E19 có/không pipeline | Trang thống kê chung; trang dòng thời gian |
| 18 | Tối ưu (INT8, compaction, chi phí), sửa lỗi; gửi thẻ sức khỏe cho tác giả các bộ dữ liệu | Báo cáo chi phí |
| 19 | Báo cáo, slide, video demo, hướng dẫn tái lập; `cdk destroy` tài nguyên thử nghiệm | Hồ sơ đề tài |

---

## 11. Rủi ro

| Rủi ro | Mức | Phương án |
|---|---|---|
| Chi phí ngoài ý muốn (Glue jobs, Athena, quên tắt EC2) | Cao | Budgets riêng, giới hạn worker và `Timeout`, workgroup Athena giới hạn, auto-stop, danh sách cấm §9.4, `cdk destroy` |
| Dữ liệu không đủ lớn để gọi là big data | Trung bình | Trọng tâm là variety/veracity của dữ liệu đa nguồn; E3 đo mở rộng 1×–50× trên engine phân tán thật (Glue jobs); thiết kế chạy nguyên trạng khi dữ liệu tăng |
| Độ phức tạp của Iceberg (tệp nhỏ, snapshot phình) | Trung bình | Ghi theo lô qua tệp sự kiện, J10 bảo trì hằng tuần, giữ snapshot có tag |
| License không cho lưu cloud/phân phối | Trung bình | Kiểm tra tuần 1, bucket riêng tư, loại bộ đó nếu cần |
| Nhãn giữa các nguồn không quy đổi được | Trung bình | Tác vụ chính `rop_binary`; còn lại để `null` |
| Lambda chậm/thiếu bộ nhớ với 4 mô hình | Trung bình | INT8, Grad-CAM theo yêu cầu, 384 px, tách mô hình ra Lambda song song |
| Colab mất phiên/hết compute unit | Trung bình | Checkpoint mỗi epoch vào `landing/_colab/`, resume; ưu tiên mô hình nhỏ |
| MongoDB Atlas M0: vượt 512 MB, chạm giới hạn kết nối/thông lượng, allowlist mở | Trung bình | Chỉ metadata (không ảnh, không embedding), TTL `jobs`, reserved concurrency Lambda, ghi ngược theo lô; mỗi thành phần một user xác thực bằng IAM role, không mật khẩu; chỉ dữ liệu công khai; dự phòng Atlas trả phí/PrivateLink (§6.4, §8) |
| Cache giữ dữ liệu cũ hoặc Upstash vượt hạn mức | Thấp–TB | Xóa key khi ghi, TTL ngắn, key có version; Redis lỗi thì đọc thẳng MongoDB; cảnh báo 80% hạn mức, cờ tắt cache trong SSM |
| Khóa hết hạn khi tiến trình còn chạy, hoặc mất khóa khi Upstash chuyển nút | Thấp–TB | Khóa chỉ để tránh làm trùng; tính đúng nằm ở fencing token và cập nhật có điều kiện trong MongoDB; heartbeat cho job dài; kiểm thử tiêm lỗi E18 |
| Phát lại dữ liệu làm vượt hạn mức Lambda, M0 hoặc Redis | Trung bình | Suy luận trên mẫu, giới hạn hệ số tua và reserved concurrency; theo dõi hạn mức trên dashboard; phát lại đầy đủ tối đa 1 lần/tháng |
| Thẻ sức khỏe bị hiểu là chỉ trích tác giả bộ dữ liệu | Thấp–TB | Liên hệ tác giả trước khi công bố; lời văn trung tính; kèm cách tái hiện từng lỗi |
| Cơ chế differential privacy cài sai | Trung bình | Dùng thư viện đã kiểm chứng (OpenDP); kiểm thử tấn công E17; chỉ tuyên bố là minh họa kỹ thuật |
| Dữ liệu dòng thời gian quá ít (18 bệnh nhân ROP) | Cao | Chỉ mô tả, không kiểm định; nêu rõ giới hạn |
| Lộ key Colab | Thấp–TB | Quyền hẹp theo prefix, Colab Secrets, xoay vòng, CloudTrail |
| Phiên bản Spark/Iceberg không khớp giữa EC2 và Glue | Thấp | Ghim Spark 3.5 + Iceberg cùng dòng phiên bản với Glue 5.0 trong Docker image của EC2; test chạy cùng job trên cả hai |

---

## 12. Sản phẩm

1. Mã nguồn: CDK, Lambda (ingest/API/inference), job Spark + Step Functions, notebook Colab, frontend React; notebook PySpark truy vấn MongoDB (Q1–Q10); quy tắc sửa dữ liệu kèm test; báo cáo Quarto bằng R.
2. Cơ sở dữ liệu MongoDB `rop_ops`: validator, index, phân quyền nhị phân, dump mẫu từ dữ liệu thật kèm script nạp và script kiểm tra (**đã có** trong `seed/`).
3. Prototype cục bộ (docker compose) chạy toàn bộ luồng MongoDB → PySpark → R không cần AWS.
4. Lakehouse ROP đa nguồn (Iceberg) với `data_version` tái lập được và báo cáo chất lượng dữ liệu.
5. Bộ 4 mô hình + ensemble (ONNX) trong registry, có model card và dòng dõi đầy đủ.
6. Hệ thống suy luận serverless, web, dashboard (Data Explorer, Lineage, Pipeline runs, Drift), cùng các trang: dashboard trực tiếp khi phát lại, tìm ca tương tự, thống kê chung có bảo vệ riêng tư, dòng thời gian bệnh nhân.
7. Công cụ `ropctl replay` và bộ kịch bản sự cố (đổi máy chụp, ảnh tối, ảnh mờ).
8. Thẻ sức khỏe cho 5 bộ dữ liệu ROP công khai.
9. Báo cáo thực nghiệm E1–E19, bảng so sánh với các phương án khác (§7.3) và chi phí thực tế.
10. Báo cáo thống kê dữ liệu ROP đa nguồn bằng R (A1–A8), tái lập theo `data_version`.
11. Hướng dẫn triển khai lại trên tài khoản AWS Free Tier mới.

## 13. Đóng góp

- **Kiến trúc lakehouse serverless chi phí gần 0** cho ảnh y tế đa nguồn, tách kho vận hành (MongoDB) và kho phân tích (Iceberg) với đồng bộ tăng dần idempotent qua Spark, không có chi phí nền.
- **Pipeline tích hợp dữ liệu ROP đa nguồn**: hợp nhất nhãn, khử trùng lặp 3 tầng (SHA256 → pHash/LSH → embedding), chia tập theo nhóm chống rò rỉ, data contracts.
- **Danh mục lỗi dữ liệu thật của 5 bộ ROP công khai** và quy trình sửa có kiểm chứng, kèm số đo mức sai lệch chỉ số mô hình khi không sửa (E11).
- **Thẻ sức khỏe cho 5 bộ dữ liệu ROP công khai**, kèm số đo mức rò rỉ và mức AUC bị thổi phồng khi chia theo ảnh: kết quả dùng được ngay cho các nghiên cứu khác dùng cùng bộ dữ liệu.
- **Mô phỏng vận hành nhiều bệnh viện trên dữ liệu thật** (phát lại có sự cố) để đo giới hạn của kiến trúc serverless miễn phí và độ nhạy phát hiện drift.
- **Kết hợp phân quyền nhị phân, tìm kiếm vector lọc theo quyền và thống kê chung có differential privacy** trong cùng một hệ thống y tế đa đơn vị.
- **Phiên bản hóa dữ liệu bằng Iceberg tag** và dòng dõi đầy đủ từ dự đoán về ảnh gốc.
- **Số đo thực nghiệm** về mở rộng Spark (1 nút vs Glue jobs), định dạng dữ liệu cho GPU T4, và suy luận serverless CPU.
- Nền tảng để cắm mô hình nghiên cứu sau này (ví dụ RoP-SR-Mamba) qua registry, không phải xây lại hạ tầng.

## 14. Quyết định cần chốt

1. Danh sách bộ dữ liệu và kết quả kiểm tra license. Khảo sát ban đầu: `KHAO_SAT_BO_DU_LIEU_ROP.md` — đã mở trang tải, đề xuất 4 bộ chính **Ostrava (RIDIRP), Shenzhen, FARFUM-RoP, ROP-VL** + HVDROPDB làm bộ phụ (đã tải và kiểm tra: chỉ 164 ảnh phân loại khác nhau, không có ID bệnh nhân; giữ cho kiểm tra chéo thiết bị và mask phân đoạn) — tổng ≈ 10.800 ảnh, ≈ 10–13 GB thô; đều công khai, CC BY 4.0 hoặc CC0; Macretina khi có bản công khai. Shenzhen đã tải và kiểm tra (có ID bệnh nhân trong xlsx; 7 cặp ảnh trùng mang ID khác nhau); ROP-VL đã tải và kiểm tra (2.020 ảnh, 8 lớp gồm GĐ4–5, metadata đầy đủ; chỉ 22 ảnh trùng Shenzhen nhưng 4 cặp khác nhãn); Ostrava đã tải và kiểm tra (6.004 ảnh, 188 bệnh nhân, 3 máy; chỉ 18 bệnh nhân có ROP, AP-ROP chỉ 1 bệnh nhân; ingest bản `images_stack_without_captions/` để bỏ chữ in đè theo máy); tổng 5 bộ ≈ 10.770 ảnh khác nhau, ≈ 6,3 GB sau khi bỏ bản sao; FARFUM-RoP đã tải và kiểm tra (1.533 ảnh RetCam3, 68 bệnh nhân, không trùng; bản công khai chỉ có nhãn plus 1/2/3; EXIF chứa ngày khám và serial máy → xác nhận bước xóa EXIF ở §6.1 là bắt buộc); còn phải tải thử để đếm ảnh và chốt cách xử lý license "non-commercial" của Ostrava.
2. Loại tài khoản AWS (trước/sau 15/07/2025) và ngân sách tháng (đề xuất $10, Glue jobs $10 tổng).
3. Region: `ap-south-1` (Mumbai). Tài khoản nằm trong một AWS Organization có chính sách chỉ mở vùng này; EMR Serverless và IAM Access Analyzer bị chặn ở mọi vùng.
4. Kho vận hành: MongoDB Atlas M0 (đã chốt); xác nhận dự án chỉ dùng dữ liệu công khai (điều kiện để chấp nhận allowlist mở của M0, §8).
5. Tác vụ chính `rop_binary` (đề xuất) và có thêm `rop_stage`/`plus_status` không.
