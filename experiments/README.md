# Thí nghiệm

Bộ đo chung `bench.py`: 1 lần khởi động + 5 lần đo, báo trung vị và IQR; bộ nhớ đỉnh là RSS của cả cây tiến trình (gồm JVM của Spark). Mỗi lần chạy ghi vào MongoDB `rop_ops.pipeline_runs` và `work/stats/bench/<thí nghiệm>_<cỡ>.csv`. Mọi cấu hình trong một thí nghiệm phải ra cùng kết quả (cột `check`).

Chạy trong container `spark`, từ thư mục gốc repo, sau các bước ở `spark/README.md`:

```powershell
docker compose -f docker/compose.yaml exec spark python3 -m experiments.make_scaled 1 10
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e10_mongo_pushdown
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e3_engines
docker compose -f docker/compose.yaml exec spark python3 -m experiments.e19_local
```

`make_scaled` chép `images` k lần vào DB riêng `rop_bench` (`_id` thêm `-r{k}`, `bench_only: true`) và xuất bản Parquet tương ứng. **Dữ liệu nhân bản chỉ dùng đo hiệu năng**, không dùng cho thống kê hay huấn luyện.

## Kết quả trên prototype (22/12/2026)

Máy: container Docker 8 nhân, MongoDB và Spark cùng máy (chưa có chi phí mạng). Thời gian là trung vị 5 lần, giây.

**E10 — truy vấn MongoDB bằng PySpark** (1× = 10.958 document, 10× = 109.580)

| Truy vấn | Cỡ | Đẩy `$match/$project` xuống Mongo | Lọc trong Spark | Parquet đã đồng bộ | Document kéo về (đẩy xuống / lọc trong Spark) |
|---|---|---|---|---|---|
| ảnh dùng được của 2 nguồn, đếm theo nguồn | 1× | 0,354 | 0,316 | 0,405 | 3.107 / 10.958 |
| | 10× | 0,179 | 0,209 | 0,351 | 31.070 / 109.580 |
| ảnh dùng được theo nguồn × nhãn | 1× | 0,334 | 0,340 | 0,360 | 10.820 / 10.958 |
| | 10× | 1,277 | 1,762 | 0,304 | 108.200 / 109.580 |
| trung vị độ nét theo thiết bị | 1× | 0,357 | 0,240 | 0,372 | 7.713 / 10.958 |
| | 10× | 1,048 | 1,079 | 0,348 | 77.130 / 109.580 |

Ở 1× ba cách gần như bằng nhau (chi phí cố định của Spark lấn át). Ở 10×: đẩy xuống giảm số document và nhanh hơn lọc trong Spark khi bộ lọc chọn lọc hoặc phải kéo nhiều trường; đọc Parquet gần như không đổi theo cỡ (0,30–0,35 s) và nhanh hơn đọc Mongo 3–4 lần ở hai truy vấn quét gần hết collection.

**E3 — cùng job (QC tổng hợp + Q2) trên 4 engine**

| Engine | 1× | 10× |
|---|---|---|
| Pandas (1 luồng) | 0,030 | 0,100 |
| DuckDB | 0,096 | 0,376 |
| Polars | 0,028 | 0,038 |
| Spark local[8] | 0,843 | 0,675 |

Ở cỡ này Spark chậm nhất (chi phí lập lịch job), Polars nhanh nhất. Chưa thấy điểm Spark nhanh hơn một tiến trình; cần đo ở 50× và trên EMR Serverless.

**E19 — có và không có pipeline** (24 câu hỏi đếm có đáp án chuẩn, 1×)

| Cách | Số câu sai | Trung vị thời gian |
|---|---|---|
| (A) đọc thẳng tệp gốc bằng Pandas | 11/24 | 0,695 s |
| (B) PySpark trên MongoDB đã nạp và sửa | 0/24 | 3,872 s |

(A) sai mọi câu cần khử trùng hoặc đối chiếu: đếm 11.141 ảnh thay vì 10.958 (sai 1,7%), HVDROPDB 485 thay vì 329 (sai 47%), không thấy 24 ảnh trùng mâu thuẫn nhãn và 22 cặp trùng giữa Shenzhen và ROP-VL. (A) nhanh hơn ở 1×. Chi tiết từng câu: `work/stats/bench/E19_answers.csv`.
