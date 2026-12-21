# Prototype cục bộ

MongoDB 7 (replica set 1 node), Redis 7, Spark 3.5 (MongoDB Spark Connector 10.4, Iceberg 1.6 với catalog Hadoop), R 4.4 + Quarto. Không tốn tiền, không cần tài khoản cloud.

Cần Docker Desktop (Compose v2) và khoảng 8 GB RAM trống. Mọi lệnh chạy từ thư mục gốc repo.

## Dựng từ đầu

```powershell
docker compose -f docker/compose.yaml up -d mongo redis
docker compose -f docker/compose.yaml run --rm seed --drop
docker compose -f docker/compose.yaml up -d --build spark r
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

Báo cáo R (A1–A5) và API (cần đã chạy `spark/repair/run.py` và `spark/jobs/export_stats.py`, xem `spark/README.md`):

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

## Xóa sạch

```powershell
docker compose -f docker/compose.yaml down -v
```

`-v` xóa cả dữ liệu MongoDB, Redis và kho Iceberg cục bộ.
