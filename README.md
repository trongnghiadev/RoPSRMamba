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
