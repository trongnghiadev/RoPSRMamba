# Trang web

React và TypeScript, build bằng Vite thành tệp tĩnh để đặt lên S3 + CloudFront (đề tài §6.9). Hiện mới chạy trên máy. Bố cục và phần lớn component gốc lấy từ [shadcn-admin](https://github.com/satnaing/shadcn-admin) của Sat Naing, và [shadcn/ui](https://github.com/shadcn-ui/ui), đều theo giấy phép MIT ([LICENSE-shadcn-admin](LICENSE-shadcn-admin), [LICENSE-shadcn-ui](LICENSE-shadcn-ui)).

| Việc | Dùng |
|---|---|
| Chuyển trang | TanStack Router, khai báo ở `src/router.tsx` |
| Đọc API, đọc lại định kỳ | TanStack Query, bọc trong `src/lib/poll.ts` và `src/lib/image.ts` |
| Bảng sắp xếp, chia trang | TanStack Table, bọc trong `src/components/DataTable.tsx` |
| Giao diện | shadcn/ui trên Radix, Tailwind 4, biểu tượng Lucide |

`src/features/<trang>/` là từng trang, `src/components/` là phần dùng chung, `src/lib/` là phần không vẽ gì. Khác shadcn-admin ở chỗ không dùng Recharts, zustand, axios và bộ biểu mẫu: biểu đồ tự vẽ vì phải cho thấy ngưỡng, phút chưa trọn, số thiếu và số có nhiễu.

| Trang | Quyền | API |
|---|---|---|
| Phát lại trực tiếp `/live/` | `ORG_STATS_VIEW` | `GET /orgs/{org}/live`, đọc lại mỗi 3 giây, dừng khi thẻ bị ẩn |
| Tải ảnh `/upload/` | `IMAGE_UPLOAD` | `POST /uploads`, `GET /uploads`, `POST /uploads/predict`; đọc lại mỗi 3 giây khi còn ảnh chờ, không thì 30 giây |
| Drift ảnh đầu vào `/drift/` | `ORG_STATS_VIEW` | `GET /orgs/{org}/drift`, đọc lại mỗi 10 giây, dừng khi thẻ bị ẩn |
| Dòng thời gian bệnh nhân `/timeline/` | `CASE_READ`, `RESULT_VIEW`, `COMPARE_VIEW` | `GET /orgs/{org}/patients`, `GET /cases/{id}/timeline` |
| Tra cứu ảnh `/explore/`; bộ lọc và số trang nằm trên địa chỉ, `?view=groups` xem các nhóm gần trùng | `IMAGE_VIEW`, `RESULT_VIEW` | `GET /orgs/{org}/images`, `GET /orgs/{org}/duplicates` |
| Chi tiết ảnh `/image/?id=`, mở từ trang tra cứu, dòng thời gian hoặc trang tải ảnh | `IMAGE_VIEW`, `RESULT_VIEW` | `GET /images/{id}` và `/prediction`, `/similar`, `/lineage`, `/gradcam` |
| Thống kê chung `/shared/` | `CROSS_ORG_AGGREGATE` | `GET /stats/shared`, `POST /stats/shared/{template}` |
| Hạ tầng `/admin/system/` | `SYSTEM_STATS_VIEW` | `GET /admin/system`, đọc lại mỗi 30 giây |
| Job suy luận `/admin/jobs/` | `JOB_ADMIN` | `GET /admin/jobs`, `POST /admin/jobs/{id}/cancel` và `/retry` |
| Dữ liệu và pipeline `/admin/data/` | `SYSTEM_STATS_VIEW` | `GET /admin/data` |
| Lịch sử pipeline `/admin/pipeline/` | `SYSTEM_STATS_VIEW` | `GET /admin/pipeline` |
| Mô hình `/admin/models/` | `MODEL_MANAGE`; kích hoạt cần `MODEL_ACTIVATE` | `GET /admin/models`, `POST /admin/models/{id}/activate` |
| Tài khoản và quyền `/admin/users/` | `ORG_USER_MANAGE` (đơn vị mình) hoặc `ORG_MANAGE` | `GET /admin/users`, `PATCH /admin/users/{id}` |
| Đơn vị `/admin/orgs/` | `ORG_MANAGE` | `GET /admin/orgs`, `PATCH /admin/orgs/{id}` |
| Bảo mật `/admin/security/` | `AUDIT_VIEW_ALL` | `GET /admin/security` |
| Nhật ký `/admin/audit/` | `AUDIT_VIEW_ORG` (đơn vị mình) hoặc `AUDIT_VIEW_ALL` | `GET /admin/audit` |

Khu quản trị chưa làm: tạo tài khoản hay đơn vị, gán vai trò quản trị hệ thống, cấp quyền liên đơn vị có người thứ hai duyệt, mở ca theo quyền hỗ trợ, số liệu của Lambda, Glue và chi phí AWS. Xem bằng tài khoản mô phỏng `usr_sysadmin`.

## Chạy trên máy

API ở cổng 8000 với `DEV_LOGIN=1` (`docker/compose.yaml` đã bật; build lại image `api` nếu nó cũ hơn `services/api/requirements.txt`), rồi:

```powershell
npm --prefix web ci
npm --prefix web run dev
```

Mở http://localhost:3000 và chọn một người dùng mô phỏng. API ở chỗ khác thì đặt `API_URL`. Trang gọi API qua `/api`; muốn bản build gọi thẳng chỗ khác thì đặt `VITE_API_BASE` lúc build.

Trên AWS không có danh sách tài khoản: trang đăng nhập đưa người dùng sang trang của Cognito rồi nhận lại mã một lần (PKCE, `src/lib/cognito.ts`). Trang web hỏi `GET /auth/config` để biết đang ở chế độ nào, nên cả hai nơi dùng chung một bản build.

Mỗi bảng ở trang thống kê chung trừ ngân sách ε thật trong MongoDB mà API đang dùng.

**Xem ảnh và Grad-CAM:** API thường không có kho tệp nên trang chi tiết chỉ hiện số liệu. Dừng nó (`docker compose -f docker/compose.yaml stop api`) rồi chạy bản đọc ảnh từ `data/raw`, từ thư mục gốc repo:

```powershell
$env:DEV_LOGIN="1"; $env:REDIS_URL="redis://localhost:6379"; python -m uvicorn --factory services.ropctl.local_api:build --host 127.0.0.1 --port 8000
```

Cần các gói trong `requirements.txt` của `services/api`, `services/ingest`, `services/inference`, và mô hình ở `work/lake/models/`. Grad-CAM chỉ tính được khi mô hình đang dùng là mô hình thật và ảnh đã có dự đoán của nó (`POST /predict`); mô hình giả lập trong seed thì trang nói rõ là không có. Đổi sang mô hình thật bằng `POST /admin/models/{id}/activate`, cần hai quản trị hệ thống (`services/api/README.md`). Tắt API lúc đang tính thì yêu cầu đó mất; 10 phút sau mới gửi lại được cho cùng ảnh.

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

Đăng nhập bằng `replay_org_ostrava`. Bỏ `--baseline` thì không theo dõi drift, và trang sẽ nói rõ điều đó. Trang Drift cần ít nhất 100 ảnh được suy luận mới có cửa sổ đầu tiên. Tệp mốc tạo bằng `experiments.e14_online_drift export`.

## Giao diện

**[DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) mô tả đầy đủ màu, chữ, khoảng cách, component, biểu đồ, trạng thái và mẫu từng trang.** Đọc trước khi thêm hay sửa giao diện. Vài điều hay cần nhất:

- Nền trắng và thang xám của shadcn-admin; xanh nước biển cho nút, liên kết và biểu đồ; có nền sáng và nền tối. Màu xếp thành ba cặp đối nhau và giữ một nghĩa ở mọi trang: vàng là chưa xong, xanh biển là máy đã làm; đỏ là hỏng hoặc vượt ngưỡng, xanh lục là đã kiểm và ổn; xanh biển là máy, xanh đêm là con người. Thẻ một con số (`Stat` ở `src/components/Card.tsx`) chọn màu bằng `tone`, biểu đồ và biểu tượng dùng bậc đậm của cùng năm họ màu đó. Trang trực tiếp có thêm nền biển sáng và hình con mắt. Chữ trên thẻ sáng luôn là màu `ink`, trên thẻ xanh đêm là trắng.
- Không lồng khung trong khung: bảng và biểu đồ nằm trong thẻ thì không có viền riêng.
- Thanh bên thu gọn được (Ctrl+B), tìm nhanh bằng Ctrl+K. Xếp cột theo bề rộng phần nội dung (`@4xl/content:`), không theo màn hình.
- Chuyển động dùng `motion`. Số chạy giữa hai lần đọc API, không tự dao động. Chuyển động lặp chỉ có ở trang trực tiếp và ảnh mô phỏng ở trang đăng nhập, đều có nút dừng; mọi trang theo cài đặt giảm chuyển động của máy.
- `public/scan.webp` (ảnh động ở trang đăng nhập) và `public/scan-still.webp` do `python -m tools.draw_scan web/public/scan.webp web/public/scan-still.webp` vẽ, cũng không lấy từ ảnh bệnh nhân. Đổi `eye.webp` thì chạy lại lệnh này. Lệnh cần Pillow, và `npm ci` trong `web/` để có phông Inter.
- `public/eye.webp` là hình minh họa do `tools/draw_eye.py` tính bằng công thức, không lấy từ ảnh bệnh nhân. `public/icon.webp` (biểu tượng trên tab) là bản thu nhỏ 64 px của nó; đổi `eye.webp` thì thu nhỏ lại: `python -c "from PIL import Image; Image.open('web/public/eye.webp').resize((64, 64), Image.LANCZOS).save('web/public/icon.webp', quality=85, method=6)"`.
- Component gốc ở `src/components/ui/` đã sửa theo kích thước và màu của dự án; thêm mới bằng `npx shadcn add <tên>` thì phải đổi lại cho khớp.
- **Mã màu chỉ nằm trong `src/styles/tokens.css`.** Bảng màu có sẵn của Tailwind đã tắt, nên lớp như `text-slate-500` không có tác dụng và `npm test` sẽ báo.
- Kết quả ROP (`Rop`, lớp `.mark`) phân biệt bằng hình: tròn là nhãn, vuông là dự đoán; đặc là có, rỗng là không, viền đứt là chưa rõ. Không dùng màu trạng thái (`Notice`) cho kết quả ROP.
- Số giả lập, chưa hiệu chỉnh, chưa xác nhận hay có nhiễu phải có nhãn `Origin` ngay cạnh. Trang trực tiếp chưa gắn nhãn nơi đo, vì `/live` không cho biết suy luận chạy trên máy hay trên Lambda.
- Chữ dùng Inter, đóng gói cùng web; số trong bảng và ô chỉ số thêm lớp `.num` để mọi chữ số rộng bằng nhau.

## Ghi chú

- Giao diện chỉ ẩn trang không có quyền; API mới là nơi kiểm quyền.
- Trang đăng nhập (`/sign-in/`) chỉ chọn tài khoản mô phỏng, không có mật khẩu. Mở thẳng một trang khi chưa đăng nhập thì được đưa tới đây rồi quay lại đúng trang đó; `redirect` chỉ nhận các trang có trong `src/lib/pages.ts`.
- Token nằm trong `sessionStorage`, sống 15 phút và được xin lại qua `/dev/login`. Khi lên AWS phần này thay bằng Cognito, và CloudFront phải chuyển `/api/*` tới API Gateway, bỏ tiền tố `/api`. CloudFront cũng cần một function thêm `index.html` vào đường dẫn thư mục (`/live/` → `/live/index.html`), nếu không mở thẳng hay tải lại các trang con sẽ lỗi; bản build đã có sẵn tệp ở từng thư mục, và `404.html` cho địa chỉ lạ. Phần này chưa có trong `infra/`.
- Giá trị chưa rõ được vẽ riêng, không gộp với "không ROP". Ô bị ẩn ghi "ẩn", không ghi 0.
- Trang tải ảnh kiểm định dạng, cỡ, ảnh trùng và tính SHA-256 ngay trên máy, rồi gửi thẳng lên kho tệp. Tên tệp không rời khỏi trình duyệt. Trang không tự nhận ra chữ in trên ảnh, nên bắt người dùng xem từng ảnh và xác nhận. Tính SHA-256 cần trang mở bằng https hoặc localhost.
- Ảnh gửi hỏng thì còn trong danh sách để gửi lại. Nếu tải lại trang trước khi gửi lại, ảnh đó hiện "Đang xử lý" tới hết 15 phút rồi báo chưa thấy ảnh.
- Chưa có: tạo ca mới khi tải ảnh, tải ảnh gốc về máy, ảnh thu nhỏ ngay trong dòng thời gian.

Kiểm tra: `npm --prefix web test` (gồm tương phản màu, màu ngoài token, tài liệu thiết kế khớp với mã và khả năng tiếp cận bằng axe) và `npm --prefix web run build` (có kiểm kiểu). jsdom không vẽ trang, nên tràn ngang và tương phản trên màn hình thật vẫn phải xem bằng trình duyệt.
