# Trang web

Next.js, xuất ra tệp tĩnh để đặt lên S3 + CloudFront (đề tài §6.9). Hiện mới chạy trên máy.

| Trang | Quyền | API |
|---|---|---|
| Phát lại trực tiếp `/live/` | `ORG_STATS_VIEW` | `GET /orgs/{org}/live`, đọc lại mỗi 3 giây, dừng khi thẻ bị ẩn |
| Dòng thời gian bệnh nhân `/timeline/` | `CASE_READ`, `RESULT_VIEW`, `COMPARE_VIEW` | `GET /orgs/{org}/patients`, `GET /cases/{id}/timeline` |
| Thống kê chung `/shared/` | `CROSS_ORG_AGGREGATE` | `GET /stats/shared`, `POST /stats/shared/{template}` |

## Chạy trên máy

API ở cổng 8000 với `DEV_LOGIN=1` (`docker/compose.yaml` đã bật; build lại image `api` nếu nó cũ hơn `services/api/requirements.txt`), rồi:

```powershell
npm --prefix web ci
npm --prefix web run dev
```

Mở http://localhost:3000 và chọn một người dùng mô phỏng. API ở chỗ khác thì đặt `API_URL`. Đặt `NEXT_TELEMETRY_DISABLED=1` nếu không muốn Next.js gửi số liệu sử dụng.

Mỗi bảng ở trang thống kê chung trừ ngân sách ε thật trong MongoDB mà API đang dùng.

**Xem phát lại trực tiếp:** `ropctl replay` ghi vào database và Redis riêng, nên API phải đọc đúng chỗ đó. Dừng API đang chạy ở cổng 8000 trước (`docker compose -f docker/compose.yaml stop api`), rồi mở ba cửa sổ từ thư mục gốc repo:

```powershell
$env:DEV_LOGIN="1"; $env:MONGO_DB="rop_replay"; $env:REDIS_URL="redis://localhost:6379/14"; python -m uvicorn services.api.app.main:app --host 127.0.0.1 --port 8000
```

```powershell
python -m services.ropctl replay --speed 60000 --orgs ostrava --device "ostrava=Clarity RetCam 3" --images 450 --sample 1 --incident camera --incident-at 250 --baseline work/e14/baseline.json
```

```powershell
npm --prefix web run dev
```

Đăng nhập bằng `replay_org_ostrava`. Bỏ `--baseline` thì không theo dõi drift, và trang sẽ nói rõ điều đó. Tệp mốc tạo bằng `experiments.e14_online_drift export`.

## Ghi chú

- Giao diện chỉ ẩn trang không có quyền; API mới là nơi kiểm quyền.
- Token nằm trong `sessionStorage`, sống 15 phút và được xin lại qua `/dev/login`. Khi lên AWS phần này thay bằng Cognito, và CloudFront phải chuyển `/api/*` tới API Gateway, bỏ tiền tố `/api`. CloudFront cũng cần một function thêm `index.html` vào đường dẫn thư mục (`/live/` → `/live/index.html`), nếu không mở thẳng hay tải lại các trang con sẽ lỗi. Phần này chưa có trong `infra/`.
- Giá trị chưa rõ được vẽ riêng, không gộp với "không ROP". Ô bị ẩn ghi "ẩn", không ghi 0.
- Chưa có: ảnh đáy mắt trong dòng thời gian (API chưa trả ảnh gốc), trang tải ảnh lên, Grad-CAM, truy vết, tìm ca tương tự.

Kiểm tra: `npm --prefix web test` và `npm --prefix web run build` (có kiểm kiểu).
