# Prototype cục bộ

MongoDB 7 (replica set 1 node), Redis 7, Spark 3.5 (MongoDB Spark Connector 10.4, Iceberg 1.6 với catalog Hadoop), R 4.4 + Quarto. Không tốn tiền, không cần tài khoản cloud.

Cần Docker Desktop (Compose v2) và khoảng 8 GB RAM trống. Mọi lệnh chạy từ thư mục gốc repo.

## Dựng từ đầu

```powershell
docker compose -f docker/compose.yaml up -d mongo redis
docker compose -f docker/compose.yaml run --rm seed --drop
docker compose -f docker/compose.yaml up -d --build spark r api
```

Bước 2 cần dump `seed/rop_ops/` (không có trong repo, xem `seed/README.md` để dựng lại).

## Kiểm tra

```powershell
docker compose -f docker/compose.yaml exec mongo mongosh --quiet --eval "rs.status().ok"
docker compose -f docker/compose.yaml exec redis redis-cli ping
docker compose -f docker/compose.yaml run --rm -T --entrypoint mongosh seed "mongodb://mongo:27017/?directConnection=true" --quiet --eval "var SEED_DIR='/seed'" --file /seed/check_server.js
docker compose -f docker/compose.yaml exec spark spark-submit docker/examples/read_datasets.py
docker compose -f docker/compose.yaml exec r quarto render docker/examples/hello.qmd --output-dir /work/work/quarto
```

Kết quả mong đợi: `1`, `PONG`, `Tất cả kiểm tra đạt.`, 5 bộ dữ liệu và `iceberg rows: 5`, tệp `work/quarto/hello.html`.

Báo cáo R (A1–A6, A8; A6 cần thêm kết quả `experiments/final_eval.py` và `experiments/leave_one_out.py`, thiếu thì được bỏ qua) và API (cần đã chạy `spark/repair/run.py` và `spark/jobs/export_stats.py`, xem `spark/README.md`):

```powershell
docker compose -f docker/compose.yaml exec r bash reports/render.sh
docker compose -f docker/compose.yaml exec spark spark-submit spark/jobs/j11_health.py
docker compose -f docker/compose.yaml exec r bash reports/render_health.sh
docker compose -f docker/compose.yaml exec api python -m pytest services/api/tests -q -p no:cacheprovider
```

Kết quả mong đợi: `work/reports/rop_stats_local-<ngày>.html` và 5 thẻ `work/reports/health_<bộ>_local-<ngày>.html`; `16 passed` (tắt Redis bằng `docker compose -f docker/compose.yaml stop redis` thì các test cần Redis được bỏ qua, phần còn lại vẫn đạt).

Trong Git Bash, đặt `MSYS_NO_PATHCONV=1` trước các lệnh có đường dẫn `/seed/...` để Git Bash không đổi thành đường dẫn Windows.

## Kết nối từ máy

| Dịch vụ | Địa chỉ |
|---|---|
| MongoDB | `mongodb://localhost:27017/?directConnection=true` |
| Redis | `redis://localhost:6379` |
| API | `http://localhost:8000/docs` (token: `docker compose -f docker/compose.yaml exec api python -m services.api.mint_token usr_bs_rop_vl`) |

Chỉ mở trên `127.0.0.1`. Đổi cổng bằng biến `MONGO_PORT`, `REDIS_PORT` (xem `.env.example`).

## Chạy lại toàn bộ từ đầu

Thứ tự: dựng dump (`seed/README.md`) → mục **Dựng từ đầu** ở trên → các lệnh Spark trong `spark/README.md` theo thứ tự (truy vấn, ghi ngược, bronze, sửa dữ liệu, xuất bảng cho R, test) → báo cáo R, `j11_health`, thẻ sức khỏe, test API (mục **Kiểm tra**) → thí nghiệm (`experiments/README.md`).

Đã chạy như vậy trên volume mới tinh (22/12/2026, image đã có sẵn): khoảng 9,5 phút, mọi bước đạt. Kết quả không phụ thuộc thời gian đo (dump, Q1–Q10, bảng sửa dữ liệu, bảng cho R, thẻ sức khỏe, đáp án E19) giống hệt lần chạy trước.

Để chạy thử trên MongoDB, Redis và kho Iceberg mới mà vẫn giữ môi trường đang dùng, đặt tên project và cổng khác. Spark, R và API vẫn ghi chung thư mục `work/` của repo, nên chuyển `work/` sang chỗ khác trước (lần chạy trên đã làm vậy để so kết quả); image dùng tag cố định nên `--build` dựng lại cả image của môi trường đang dùng.

```powershell
$env:MONGO_PORT=27117; $env:REDIS_PORT=6479; $env:API_PORT=8100
docker compose -p rop-fresh -f docker/compose.yaml up -d mongo redis
```

rồi thêm `-p rop-fresh` vào mọi lệnh sau; xong thì `docker compose -p rop-fresh -f docker/compose.yaml down -v` và `Remove-Item Env:MONGO_PORT,Env:REDIS_PORT,Env:API_PORT` để các lệnh sau trong cùng phiên quay về cổng mặc định.

## Xóa sạch

```powershell
docker compose -f docker/compose.yaml down -v
```

`-v` xóa cả dữ liệu MongoDB, Redis và kho Iceberg cục bộ.
