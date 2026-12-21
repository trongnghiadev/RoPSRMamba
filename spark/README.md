# Spark: truy vấn MongoDB (Q1–Q10)

Đề tài §6.11. Chạy trong container `spark` của prototype (`docker/README.md`), sau khi đã nạp dump.

| Tệp | Việc |
|---|---|
| `common/mongo.py` | Đọc MongoDB (đẩy `$match/$project` xuống máy chủ), ghi ngược theo `_id`, schema tường minh |
| `queries/queries.py` | Q1–Q10, mỗi hàm trả về DataFrame |
| `queries/run_all.py` | Chạy Q1–Q10, ghi Parquet vào `work/stats/`, in thời gian |
| `queries/check_answers.py` | So kết quả với đáp án chuẩn `ref/query_answers.csv` và với MongoDB; sai là lỗi |
| `queries/write_back.py` | Ghi `dup_summary` về `images`, chỉ ghi document thay đổi |
| `tests/` | Số dòng đọc qua Spark = `countDocuments`, đẩy lọc, kiểu Int64, `labels.raw` dạng JSON |
| `../notebooks/pyspark_mongo_queries.ipynb` | Notebook chạy Q1–Q10 và kiểm đáp án |

```powershell
docker compose -f docker/compose.yaml exec spark spark-submit spark/queries/run_all.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/queries/check_answers.py
docker compose -f docker/compose.yaml exec spark spark-submit spark/queries/write_back.py
docker compose -f docker/compose.yaml exec spark python3 -m pytest spark/tests -q -p no:cacheprovider
docker compose -f docker/compose.yaml exec spark jupyter nbconvert --to notebook --execute --inplace notebooks/pyspark_mongo_queries.ipynb
```

## Đáp án chuẩn

`ref/query_answers.csv` do `tools/query_answers.py` sinh ra từ **tệp gốc** trong `data/raw/` (tự liệt kê tệp, tự băm SHA256, tự lấy nhãn và mã bệnh nhân từ tên tệp, thư mục, xlsx gốc), không đọc dump hay bảng kê của bước dựng dump. Riêng số cặp trùng gần giữa Shenzhen và ROP-VL lấy từ khảo sát (tương quan mạch máu).

```powershell
python -I tools/query_answers.py .
```

Ghi chú: đếm bệnh nhân/ca chỉ theo `images.patient_key` sẽ thiếu bệnh nhân có toàn bộ ảnh trùng tuyệt đối với ảnh của người khác (Shenzhen: 482 thay vì 483). Q1 đếm cả các bản trùng đã gộp trong `also_seen_at`.
