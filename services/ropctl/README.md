# ropctl

`local_api.py` là API trên máy có ảnh thật từ `data/raw` và Grad-CAM, nhận được ảnh tải lên (lưu ở `work/local_api/landing/`), để xem trang web (`web/README.md`); test của nó cần MongoDB. Phần còn lại là phát lại lượt khám.

## replay: phát lại lượt khám

Đóng vai nhiều bệnh viện gửi ảnh lên cùng lúc (đề tài §6.15.1): tải ảnh theo lịch → ingest → `POST /predict` → suy luận → MongoDB, bộ đếm Redis, phát hiện drift.

```powershell
python -m services.ropctl replay --speed 60000 --orgs ostrava --device "ostrava=Clarity RetCam 3" --images 450 --sample 1 --incident camera --incident-at 250 --baseline work/e14/baseline.json
```

Cần MongoDB và Redis của prototype, `data/raw`, dump seed, mô hình đã đăng ký ở `work/lake/models/`, và các gói trong `requirements.txt` của `services/api`, `services/ingest`, `services/inference`. `--dry-run` chỉ in lịch.

- **Chạy cục bộ:** ingest, API, hàm suy luận và bộ phát hiện drift là mã thật; S3 là thư mục tạm, SQS là hàng đợi trong bộ nhớ. Thông lượng, độ trễ đo được là của máy đang chạy, **không phải của Lambda**. Đo trên AWS thì dùng `experiments/e13_replay.py`, cùng lịch phát lại.
- **Tách khỏi dữ liệu chính:** ghi vào database `rop_replay` và Redis số 14. Mỗi lần chạy xóa kết quả lần trước của đúng các đơn vị được chọn. Một đơn vị chỉ có một phiên phát lại (`lock:replay:{org}`); mất khóa thì dừng. Hai phiên song song phải dùng cùng mô hình.
- **Thời gian:** ngày khám của các bộ rải nhiều năm và phần lớn là giả lập (`simulated_fields`), nên lịch chỉ giữ thứ tự và bỏ ngày không có ca. Giờ trong ngày và khoảng 20 giây giữa hai ảnh là quy ước của công cụ. Hệ số tua `--speed 1440` là một ngày thành một phút.
- **Bỏ ảnh cũ:** `--since "rop_vl=2022-01-01"` chỉ lấy ca khám từ ngày đó. Cần cho ROP-VL vì mốc drift lấy từ ảnh 9/2022–10/2023: ảnh trước 2015 bị báo, ảnh 2019–2020 cũng có thể bị báo dù không có sự cố.
- **Mẫu suy luận:** mặc định 20 % ảnh, chọn theo băm nên lần nào cũng như nhau. Ảnh đang cách ly trong dump không được phát lại.
- **Sự cố** (`--incident`), từ ảnh thứ `--incident-at` của một đơn vị:
  - `camera`: thay bằng ảnh Forus Neo của HVDROPDB. Chỉ có 160 ảnh nên hết thì lấy lại, mỗi lần thêm một chú thích vào tệp để thành ảnh mới; pixel không đổi.
  - `dark`, `blur`: làm tối một nửa, làm mờ Gauss sigma 2.
  - Ảnh sự cố nằm ở `landing/.../replay-<sự cố>/`.
- **Kết quả** ghi vào `work/replay/<giờ>.json`: độ trễ từ lúc tải lên đến lúc có dự đoán, hàng đợi dài nhất, tin vào DLQ, số ảnh **được suy luận** từ lúc sự cố đến lúc báo mới bật (`detected_after`; với mẫu 20 % thì số ảnh tải lên gấp khoảng năm lần). `images_per_min` gồm cả lúc chờ lịch, chỉ là thông lượng tối đa khi hàng đợi luôn đầy. `live_done` để trống khi phiên dài hơn hai giờ, vì bộ đếm đã hết hạn. Thiếu dự đoán hoặc có tin vào DLQ thì thoát mã 1.
- Luồng phát lại gồm cả ảnh huấn luyện, nên tỉ lệ báo nhầm và kết quả ROP ở đây không thay cho số đo trên tập kiểm tra.

Chạy thử trên máy phát triển (8 luồng CPU, 3 hàm suy luận, DenseNet-121, 24/12/2026):

| Lần chạy | Ảnh | Thông lượng | Kết quả |
|---|---:|---:|---|
| Năm đơn vị gửi dồn cùng lúc (`--speed 10000000 --images 30 --sample 1`) | 150 | 202 ảnh/phút | đủ dự đoán, không có tin vào DLQ |
| Ostrava đổi sang Forus Neo ở ảnh 250 (lệnh ở trên) | 450 | 130 ảnh/phút | không báo trước sự cố; báo sau 150 ảnh |
| ROP-VL từ 2022, đổi sang Forus Neo ở ảnh 400 (`--orgs rop_vl --since "rop_vl=2022-01-01" --images 660 --sample 1`) | 660 | 110 ảnh/phút | không báo trước sự cố (luồng có cả ảnh làm mốc); báo sau 200 ảnh |

Test: `python -m pytest services/ropctl/tests` (phần phát lại cần MongoDB, Redis).
