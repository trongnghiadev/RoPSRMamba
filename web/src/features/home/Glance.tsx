import { Origin, Status } from "@/components/Common";
import { Num } from "@/components/Glass";
import { type AuditData, type DataData, type JobsData, type ModelsData, type OrgsData, type SecurityData, type SystemData, troubled, type UsersData } from "@/lib/admin";
import { type DriftData, staleDays, status } from "@/lib/drift";
import { int } from "@/lib/format";
import { useGet } from "@/lib/image";
import type { LiveData } from "@/lib/live";
import { eps, type Menu } from "@/lib/shared";
import { stage, type Upload } from "@/lib/upload";

type Pick = { value: number; show?: (n: number) => string; unit: string; fake?: boolean; pill?: { kind: "neutral" | "success" | "warning" | "error"; text: string } } | string;

/** Số mới nhất của một trang, đọc một lần khi mở trang chính. Không đọc được thì nói vậy, không hiện 0. */
function Read<T>({ path, pick }: { path: string; pick: (data: T) => Pick }) {
  const { data, error } = useGet<T>(path);
  if (error) return <p className="note">Chưa đọc được số của trang này.</p>;
  if (!data) return <p role="status" className="note">Đang đọc số…</p>;
  const got = pick(data);
  if (typeof got === "string") return <p className="note">{got}</p>;
  return (
    <>
      <div>
        <p className="flex flex-wrap items-baseline gap-x-2.5"><span className="value text-[2.5rem]"><Num value={got.value} show={got.show} /></span>{got.fake && <Origin of="simulated" />}</p>
        <p className="note mt-1">{got.unit}</p>
      </div>
      {got.pill && <div className="mt-auto"><Status kind={got.pill.kind}>{got.pill.text}</Status></div>}
    </>
  );
}

const uploads = (list: Upload[]): Pick => {
  if (!list.length) return "Bạn chưa tải ảnh nào trong 30 ngày qua.";
  const look = list.filter((u) => stage(u) === "look").length;
  return { value: list.filter((u) => stage(u) === "wait").length, unit: "ảnh đang chờ", pill: look ? { kind: "warning", text: `${int(look)} ảnh cần xem lại` } : undefined };
};

const live = (d: LiveData): Pick => ({ value: d.total.done, unit: `ảnh có dự đoán trong ${d.minutes.length} phút`, pill: d.total.failed ? { kind: "error", text: `${int(d.total.failed)} ảnh lỗi` } : undefined });

const drift = (d: DriftData): Pick => {
  if (!d.watched) return "Đơn vị chưa có số liệu so sánh.";
  const { kind, text } = status(d), days = staleDays(d);
  if (!d.windows.length) return text;          // chưa so được cửa sổ nào thì không có số để hiện
  return { value: d.alert.length, unit: `trên ${Object.keys(d.features).length} đặc trưng đang báo`, pill: days ? { kind: "neutral", text: `Số cũ: ${int(days)} ngày chưa so ảnh mới` } : { kind, text: kind === "warning" ? "Đang báo" : kind === "success" ? "Không báo" : "Chưa kết luận" } };
};

const shared = (m: Menu): Pick => ({ value: m.epsilon_remaining, show: eps, unit: `còn trên ${eps(m.epsilon_budget)} ε tháng này` });

const system = (d: SystemData): Pick => {
  const bad = troubled(d).length;
  return { value: d.parts.filter((p) => p.state === "ok" || p.state === "set").length, unit: `trên ${d.parts.length} phần sẵn sàng`, pill: bad ? { kind: "warning", text: `${int(bad)} phần cần xem` } : undefined };
};
const jobs = (d: JobsData): Pick => ({ value: d.total, unit: "job trong 7 ngày", fake: d.simulated > 0, pill: d.by_status.failed ? { kind: "error", text: `${int(d.by_status.failed)} job lỗi` } : undefined });
const data = (d: DataData): Pick => ({ value: d.sources.reduce((n, s) => n + (s.by_status.ingested ?? 0), 0), unit: `ảnh đang dùng, từ ${int(d.sources.length)} nguồn` });
const models = (d: ModelsData): Pick => ({ value: d.models.length, unit: "mô hình đã đăng ký", pill: d.models.find((m) => m._id === d.active)?.simulated ? { kind: "warning", text: "Đang dùng bản giả lập" } : undefined });
const users = (d: UsersData): Pick => { const off = d.users.filter((u) => u.status === "disabled").length; return { value: d.users.filter((u) => u.status === "active").length, unit: "tài khoản đang dùng", fake: d.users.some((u) => u.simulated), pill: off ? { kind: "neutral", text: `${int(off)} tài khoản đã khóa` } : undefined }; };
const orgs = (d: OrgsData): Pick => { const off = d.orgs.filter((o) => o.status === "locked").length; return { value: d.orgs.length - off, unit: "đơn vị đang mở", fake: d.orgs.some((o) => o.simulated), pill: off ? { kind: "neutral", text: `${int(off)} đơn vị đã khóa` } : undefined }; };
const security = (d: SecurityData): Pick => {
  const bad = d.checks.filter((c) => c.state === "bad").length;
  return { value: d.checks.filter((c) => c.state === "ok").length, unit: `trên ${d.checks.length} điều kiểm đạt`, pill: bad ? { kind: "error", text: `${int(bad)} điều cần sửa` } : undefined };
};
const audit = (d: AuditData): Pick => ({ value: d.total, unit: "việc đã ghi" });

const ADMIN: Record<string, React.ReactElement> = {
  "/admin/system/": <Read path="/admin/system" pick={system} />, "/admin/jobs/": <Read path="/admin/jobs?days=7" pick={jobs} />, "/admin/data/": <Read path="/admin/data" pick={data} />,
  "/admin/models/": <Read path="/admin/models" pick={models} />, "/admin/users/": <Read path="/admin/users" pick={users} />, "/admin/orgs/": <Read path="/admin/orgs" pick={orgs} />,
  "/admin/security/": <Read path="/admin/security" pick={security} />, "/admin/audit/": <Read path="/admin/audit" pick={audit} />,
};

/** Trang có số thì hiện số, không thì hiện mô tả. Dòng thời gian không có số: đọc danh sách bệnh nhân chỉ để đếm là mở dữ liệu khi chưa cần. */
export function Glance({ href, org, about }: { href: string; org: string | null; about: string }) {
  const at = org && `/orgs/${encodeURIComponent(org)}`;
  if (href in ADMIN) return ADMIN[href];
  if (href === "/shared/") return <Read path="/stats/shared" pick={shared} />;
  if (at && href === "/upload/") return <Read path="/uploads" pick={uploads} />;
  if (at && href === "/live/") return <Read path={`${at}/live?minutes=15`} pick={live} />;
  if (at && href === "/drift/") return <Read path={`${at}/drift`} pick={drift} />;
  return <p className="note">{about}</p>;
}
