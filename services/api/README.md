# API cục bộ

FastAPI cho prototype (đề tài §6.14, §6.14.1; phân quyền theo `DE_XUAT_HE_THONG_WEBSITE.md` §9). Chạy trong container `api` của `docker/compose.yaml`.

| Route | Quyền cần | Cache Redis |
|---|---|---|
| `GET /jobs/{id}` | `RESULT_VIEW` | `job:{id}:v1`, 10 s khi đang chạy, 1 giờ khi xong |
| `GET /images/{id}/prediction` | `RESULT_VIEW` | `pred:{org}:{image_id}:{model_version}`, 1 giờ; `model:active` 5 phút |
| `GET /orgs/{org}/cases` | `CASE_READ` | `cases:{org}:p1:v{n}`, 5 phút; tạo/sửa ca tăng `cases_ver:{org}` |
| `GET /orgs/{org}/dashboard` | `ORG_STATS_VIEW` | `dash:...`, 5 phút, nạp lại kiểu single-flight (`lock:fill:{key}`) |
| `POST /orgs/{org}/users/{uid}/permissions` | `ORG_USER_MANAGE` | ghi MongoDB + audit, rồi xóa `perm:{uid}` |

- **Quyền:** mỗi request đọc `perm:{user}` (`effective_mask`, `perm_version`; 15 phút) hoặc MongoDB. Token mang `pv`; lệch với `perm_version` → `401 perm_stale`, nên thu hồi quyền có hiệu lực ngay request kế tiếp. Thiếu bit → 403; bản ghi của đơn vị khác → 404.
- **Rate limit:** `rl:{user}:{route}:{phút}` bằng `INCR` + `EXPIRE`, mặc định 120 request/phút (`RATE_LIMIT_PER_MIN`).
- **Redis chỉ là cache:** lỗi Redis coi như trượt cache, API đọc MongoDB. Sau một lỗi, API bỏ qua Redis ít nhất 5 s (lâu hơn nếu lần lỗi chậm). Đo trên prototype: request đầu tiên sau khi tắt container Redis mất 8 s (chờ tra DNS tên `redis`), các request sau khoảng 7 ms.
- **Khóa phân tán** (`app/locks.py`): `SET NX PX` + `INCR fence` trong một script Lua; nhả và gia hạn đều so token. Tính đúng do MongoDB giữ bằng `fenced_update` (`last_fence`).
- **Token giả lập:** người dùng mô phỏng không có mật khẩu nên không có route đăng nhập; `python -m services.api.mint_token <user_id>` in token.

Test chạy trên bản sao `rop_api_test` (không đụng `rop_ops`) và Redis DB 15. Có test ép khóa hết hạn giữa chừng: tiến trình cũ ghi với fence cũ bị MongoDB từ chối.
