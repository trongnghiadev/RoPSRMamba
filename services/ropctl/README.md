# ropctl

## replay: phát lại lượt khám

Đóng vai nhiều bệnh viện gửi ảnh lên cùng lúc (đề tài §6.15.1): tải ảnh theo lịch → ingest → `POST /predict` → suy luận → MongoDB, bộ đếm Redis, phát hiện drift.

```powershell
python -m services.ropctl replay --speed 60000 --orgs ostrava --device "ostrava=Clarity RetCam 3" --images 450 --sample 1 --incident camera --incident-at 250 --baseline work/e14/baseline.json
```

Cần MongoDB và Redis của prototype, `data/raw`, dump seed, mô hình đã đăng ký ở `work/lake/models/`, và các gói trong `requirements.txt` của `services/api`, `services/ingest`, `services/inference`. `--dry-run` chỉ in lịch.

- **Chạy cục bộ:** ingest, API, hàm suy luận và bộ phát hiện drift là mã thật; S3 là thư mục tạm, SQS là hàng đợi trong bộ nhớ. Thông lượng, độ trễ đo được là của máy đang chạy, **không phải của Lambda**. Chưa có chế độ gửi lên AWS.
- **Tách khỏi dữ liệu chính:** ghi vào database `rop_replay` và Redis số 14. Mỗi lần chạy xóa kết quả lần trước của đúng các đơn vị được chọn. Một đơn vị chỉ có một phiên phát lại (`lock:replay:{org}`); mất khóa thì dừng.
- **Thời gian:** ngày khám của các bộ rải nhiều năm và phần lớn là giả lập (`simulated_fields`), nên lịch chỉ giữ thứ tự và bỏ ngày không có ca. Giờ trong ngày và khoảng 20 giây giữa hai ảnh là quy ước của công cụ. Hệ số tua `--speed 1440` là một ngày thành một phút.
- **Mẫu suy luận:** mặc định 20 % ảnh, chọn theo băm nên lần nào cũng như nhau. Ảnh đang cách ly trong dump không được phát lại.
- **Sự cố** (`--incident`), từ ảnh thứ `--incident-at` của một đơn vị:
  - `camera`: thay bằng ảnh Forus Neo của HVDROPDB. Chỉ có 160 ảnh nên hết thì lấy lại, mỗi lần thêm một chú thích vào tệp để thành ảnh mới; pixel không đổi.
  - `dark`, `blur`: làm tối một nửa, làm mờ Gauss sigma 2.
  - Ảnh sự cố nằm ở `landing/.../replay-<sự cố>/`.
- **Kết quả** ghi vào `work/replay/<giờ>.json`: độ trễ từ lúc tải lên đến lúc có dự đoán, hàng đợi dài nhất, tin vào DLQ, số ảnh từ lúc sự cố đến lúc báo (`detected_after`). Thiếu dự đoán hoặc có tin vào DLQ thì thoát mã 1.
- Luồng phát lại gồm cả ảnh huấn luyện, nên tỉ lệ báo nhầm và kết quả ROP ở đây không thay cho số đo trên tập kiểm tra.

Test: `python -m pytest services/ropctl/tests` (phần phát lại cần MongoDB, Redis).
