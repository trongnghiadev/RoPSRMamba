# RoPSRMamba — Lakehouse dữ liệu lớn cho ảnh đáy mắt ROP

Hệ thống dữ liệu lớn trên AWS (Free Tier) cho ảnh đáy mắt bệnh võng mạc trẻ sinh non (ROP): thu nhận đa nguồn, xử lý phân tán bằng Spark, lakehouse Iceberg, kho vận hành MongoDB, cache Redis, thống kê bằng R, phục vụ mô hình serverless.

> Kết quả là sản phẩm học thuật, **không dùng cho chẩn đoán**. Chỉ dùng bộ dữ liệu công khai đã khử định danh.

## Tài liệu

| Tệp | Nội dung |
|---|---|
| [DE_TAI_HE_THONG_BIGDATA_ROP_AWS.md](DE_TAI_HE_THONG_BIGDATA_ROP_AWS.md) | Đề tài chính: kiến trúc, thiết kế, thực nghiệm, kế hoạch |
| [KHAO_SAT_BO_DU_LIEU_ROP.md](KHAO_SAT_BO_DU_LIEU_ROP.md) | Khảo sát và kiểm tra 5 bộ dữ liệu ROP công khai |
| [DE_XUAT_HE_THONG_WEBSITE.md](DE_XUAT_HE_THONG_WEBSITE.md) | Đề xuất website MVP (phân quyền nhị phân §9) |
| [seed/README.md](seed/README.md) | Dump MongoDB mẫu `rop_ops`: cách dựng, nạp, kiểm tra |
| [docker/README.md](docker/README.md) | Prototype cục bộ: MongoDB, Redis, Spark, R bằng Docker Compose |

## Cấu trúc thư mục

Mỗi khối của hệ thống có thư mục mã riêng; thư mục chưa có sẽ thêm dần theo kế hoạch.

```text
docker/            prototype cục bộ (compose, image Spark và R)
seed/              dump MongoDB mẫu, validator, phân quyền, script nạp và kiểm tra
tools/             dựng và kiểm tra dump
services/
  ingest/          thu nhận: Lambda kiểm tra ảnh, SHA256, xóa EXIF, ghi MongoDB
  api/             API (FastAPI): xác thực, phân quyền, cache và khóa Redis, thống kê chung
  inference/       suy luận ONNX, Grad-CAM
  registry/        đăng ký mô hình
spark/
  common/          đọc/ghi MongoDB từ PySpark, schema
  jobs/            J1–J11: đồng bộ, QC, khử trùng, hợp nhất nhãn, chia tập, phiên bản dữ liệu
  queries/         truy vấn Q1–Q10 trên MongoDB và Iceberg
  repair/          quy tắc sửa dữ liệu kèm test
notebooks/         notebook truy vấn Q1–Q10
ref/               đáp án chuẩn của truy vấn, số liệu công bố của từng bộ dữ liệu
reports/           báo cáo thống kê Quarto A1–A8 (R), thẻ sức khỏe
colab/             notebook huấn luyện trên Colab
web/               giao diện: upload, kết quả, dashboard, quản trị, thống kê chung, tìm ca, dòng thời gian
infra/             AWS CDK: bucket, Athena, ngân sách, Glue, IAM
experiments/       thí nghiệm E1–E19
tests/             kiểm thử
```

## Dữ liệu

Repo **không chứa dữ liệu ảnh** hay dump sinh ra. Tải 5 bộ dữ liệu từ nguồn gốc (link và license trong `KHAO_SAT_BO_DU_LIEU_ROP.md`) vào `data/raw/`, rồi dựng dump:

```bash
python -I tools/build_seed.py .
python -I tools/check_seed.py .
```

Mỗi bộ dữ liệu có license riêng (CC BY 4.0, CC0 kèm ghi chú phi thương mại…); hãy trích dẫn đúng bài báo gốc khi dùng.

## Đóng góp

Sau khi clone, bật git hook của repo:

```bash
git config core.hooksPath .githooks
```

Hook kiểm tra commit message (`<loại>(<phạm vi>): <mô tả>`), chặn tệp dữ liệu, bí mật và tệp > 1 MB. Mỗi thay đổi làm trên nhánh riêng rồi gộp vào `main` qua Pull Request; CI chạy lại cùng các kiểm tra.
