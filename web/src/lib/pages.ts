import { Activity, CalendarDays, ChartColumn, Gauge, Upload } from "lucide-react";

/** `group`: nhóm trong thanh bên. */
export const PAGES = [
  { href: "/upload/", icon: Upload, group: "Ảnh và bệnh nhân", name: "Tải ảnh", about: "Tải ảnh đáy mắt lên, xem ảnh đã được nhận và có dự đoán chưa.", needs: ["IMAGE_UPLOAD"], who: "kỹ thuật viên và bác sĩ" },
  { href: "/timeline/", icon: CalendarDays, group: "Ảnh và bệnh nhân", name: "Dòng thời gian bệnh nhân", about: "Mọi lượt khám của một bệnh nhân: nhãn, dự đoán của mô hình và các mốc.", needs: ["CASE_READ", "RESULT_VIEW", "COMPARE_VIEW"], who: "bác sĩ" },
  { href: "/live/", icon: Activity, group: "Vận hành mô hình", name: "Phát lại trực tiếp", about: "Số ảnh đã có dự đoán, số đang chờ, độ trễ và cảnh báo drift theo từng phút.", needs: ["ORG_STATS_VIEW"], who: "quản trị đơn vị" },
  { href: "/drift/", icon: Gauge, group: "Vận hành mô hình", name: "Drift ảnh đầu vào", about: "Ảnh mới của đơn vị khác ảnh dùng để huấn luyện bao nhiêu, theo từng 100 ảnh.", needs: ["ORG_STATS_VIEW"], who: "quản trị đơn vị" },
  { href: "/shared/", icon: ChartColumn, group: "Liên đơn vị", name: "Thống kê chung", about: "Bảng gộp nhiều đơn vị, có thêm nhiễu để không lộ từng bệnh nhân.", needs: ["CROSS_ORG_AGGREGATE"], who: "người được cấp quyền thống kê liên đơn vị" },
] as const;

/** Mở từ một ảnh cụ thể nên không có trong menu. */
export const IMAGE_PAGE = { href: "/image/", name: "Chi tiết ảnh", needs: ["IMAGE_VIEW", "RESULT_VIEW"], who: "người được xem ảnh và kết quả của đơn vị" } as const;

/** Địa chỉ `path` có đúng là trang `href` không; `/live` và `/live/` là một. */
export const isAt = (href: string, path: string) => path.replace(/\/?$/, "/") === href;

export const allowed = (needs: readonly string[], permissions: string[]) => needs.every((n) => permissions.includes(n));

/** Các nhóm còn ít nhất một trang tài khoản này mở được, theo thứ tự khai báo. */
export function groups(permissions: string[]) {
  const open = PAGES.filter((p) => allowed(p.needs, permissions));
  return [...new Set(open.map((p) => p.group))].map((name) => ({ name, pages: open.filter((p) => p.group === name) }));
}
