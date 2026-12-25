import { Activity, Boxes, Building2, CalendarDays, ChartColumn, Database, Gauge, History, Images, ListChecks, ScrollText, Server, ShieldCheck, Upload, UsersRound } from "lucide-react";

/** `group`: nhóm trong thanh bên. `needs`: phải có đủ mọi mục; mục viết `A|B` thì có một trong hai là được. */
export const PAGES = [
  { href: "/upload/", icon: Upload, group: "Ảnh và bệnh nhân", name: "Tải ảnh", about: "Tải ảnh đáy mắt lên, xem ảnh đã được nhận và có dự đoán chưa.", needs: ["IMAGE_UPLOAD"], who: "kỹ thuật viên và bác sĩ" },
  { href: "/explore/", icon: Images, group: "Ảnh và bệnh nhân", name: "Tra cứu ảnh", about: "Lọc ảnh của đơn vị theo nhãn, tập chia, lưu ý, máy chụp; xem các ảnh gần như trùng nhau.", needs: ["IMAGE_VIEW", "RESULT_VIEW"], who: "người được xem ảnh và kết quả của đơn vị" },
  { href: "/timeline/", icon: CalendarDays, group: "Ảnh và bệnh nhân", name: "Dòng thời gian bệnh nhân", about: "Mọi lượt khám của một bệnh nhân: nhãn, dự đoán của mô hình và các mốc.", needs: ["CASE_READ", "RESULT_VIEW", "COMPARE_VIEW"], who: "bác sĩ" },
  { href: "/live/", icon: Activity, group: "Vận hành mô hình", name: "Phát lại trực tiếp", about: "Số ảnh đã có dự đoán, số đang chờ, độ trễ và cảnh báo drift theo từng phút.", needs: ["ORG_STATS_VIEW"], who: "quản trị đơn vị" },
  { href: "/drift/", icon: Gauge, group: "Vận hành mô hình", name: "Drift ảnh đầu vào", about: "Ảnh mới của đơn vị khác ảnh dùng để huấn luyện bao nhiêu, theo từng 100 ảnh.", needs: ["ORG_STATS_VIEW"], who: "quản trị đơn vị" },
  { href: "/shared/", icon: ChartColumn, group: "Liên đơn vị", name: "Thống kê chung", about: "Bảng gộp nhiều đơn vị, có thêm nhiễu để không lộ từng bệnh nhân.", needs: ["CROSS_ORG_AGGREGATE"], who: "người được cấp quyền thống kê liên đơn vị" },
  { href: "/admin/system/", icon: Server, group: "Quản trị", name: "Hạ tầng", about: "MongoDB, Redis, hàng đợi, kho tệp và mô hình có đang chạy không.", needs: ["SYSTEM_STATS_VIEW"], who: "quản trị hệ thống" },
  { href: "/admin/jobs/", icon: ListChecks, group: "Quản trị", name: "Job suy luận", about: "Số job theo ngày, thời gian chạy, job lỗi; hủy hoặc chạy lại job.", needs: ["JOB_ADMIN"], who: "quản trị hệ thống" },
  { href: "/admin/data/", icon: Database, group: "Quản trị", name: "Dữ liệu và pipeline", about: "Ảnh theo nguồn, phiên bản dữ liệu huấn luyện, lần đồng bộ và các lần đo tốc độ.", needs: ["SYSTEM_STATS_VIEW"], who: "quản trị hệ thống" },
  { href: "/admin/pipeline/", icon: History, group: "Quản trị", name: "Lịch sử pipeline", about: "Mỗi lần chạy pipeline dữ liệu: từng bước mất bao lâu, dừng ở đâu, tạo ra phiên bản nào.", needs: ["SYSTEM_STATS_VIEW"], who: "quản trị hệ thống" },
  { href: "/admin/models/", icon: Boxes, group: "Quản trị", name: "Mô hình", about: "Các mô hình đã đăng ký và mô hình đang dùng. Kích hoạt cần hai người.", needs: ["MODEL_MANAGE"], who: "quản trị hệ thống" },
  { href: "/admin/users/", icon: UsersRound, group: "Quản trị", name: "Tài khoản và quyền", about: "Ai có quyền gì, vì sao có; cấp thêm, chặn quyền hoặc khóa tài khoản.", needs: ["ORG_USER_MANAGE|ORG_MANAGE"], who: "quản trị đơn vị và quản trị hệ thống" },
  { href: "/admin/orgs/", icon: Building2, group: "Quản trị", name: "Đơn vị", about: "Tính năng từng đơn vị được bật; khóa hoặc mở đơn vị.", needs: ["ORG_MANAGE"], who: "quản trị hệ thống" },
  { href: "/admin/security/", icon: ShieldCheck, group: "Quản trị", name: "Bảo mật", about: "Quyền sai lệch, tài khoản chưa có xác thực hai lớp, quyền hỗ trợ đang mở.", needs: ["AUDIT_VIEW_ALL"], who: "quản trị hệ thống" },
  { href: "/admin/audit/", icon: ScrollText, group: "Quản trị", name: "Nhật ký", about: "Ai đã đổi quyền, đổi mô hình, hủy job hay hỏi thống kê chung, vào lúc nào.", needs: ["AUDIT_VIEW_ORG|AUDIT_VIEW_ALL"], who: "quản trị đơn vị và quản trị hệ thống" },
] as const;

/** Mở từ một ảnh cụ thể nên không có trong menu. */
export const IMAGE_PAGE = { href: "/image/", name: "Chi tiết ảnh", needs: ["IMAGE_VIEW", "RESULT_VIEW"], who: "người được xem ảnh và kết quả của đơn vị" } as const;

export const SIGN_IN = { href: "/sign-in/", name: "Đăng nhập" } as const;

/** Địa chỉ `path` có đúng là trang `href` không; `/live` và `/live/` là một. */
export const isAt = (href: string, path: string) => path.replace(/\/?$/, "/") === href;

export const allowed = (needs: readonly string[], permissions: string[]) => needs.every((n) => n.split("|").some((one) => permissions.includes(one)));

export const pageOf = (path: string) => [...PAGES, IMAGE_PAGE].find((p) => isAt(p.href, path));

/** Đường tới trang đăng nhập, nhớ trang đang định mở. Đang trên đường tới đó rồi thì giữ nguyên, không lồng hai lần. */
export const signInFrom = (here: string) => (here === "/" ? SIGN_IN.href : isAt(SIGN_IN.href, here.split("?")[0]) ? here : `${SIGN_IN.href}?redirect=${encodeURIComponent(here)}`);

/** Nơi tới sau khi đăng nhập: chỉ nhận trang có trong danh sách mà tài khoản mở được, còn lại về trang chính. Nhờ vậy địa chỉ lạ trong `redirect` không dẫn ra ngoài. */
export function landing(wanted: string | undefined, permissions: string[]) {
  const [path, query] = (wanted ?? "").split("?"), page = pageOf(path);
  return page && allowed(page.needs, permissions) ? page.href + (query ? `?${query}` : "") : "/";
}

/** Các nhóm còn ít nhất một trang tài khoản này mở được, theo thứ tự khai báo. */
export function groups(permissions: string[]) {
  const open = PAGES.filter((p) => allowed(p.needs, permissions));
  return [...new Set(open.map((p) => p.group))].map((name) => ({ name, pages: open.filter((p) => p.group === name) }));
}
