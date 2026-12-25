import { Origin, Status } from "@/components/Common";
import { Card, Num, type Tone, TONES, alarm, verdict } from "@/components/Card";
import { Link } from "@/components/Link";
import { type AuditData, type DataData, type JobsData, type ModelsData, type OrgsData, type SecurityData, type SystemData, troubled, type UsersData } from "@/lib/admin";
import { type DriftData, staleDays, status } from "@/lib/drift";
import type { Summary } from "@/lib/explore";
import { int } from "@/lib/format";
import { useGet } from "@/lib/image";
import type { PAGES } from "@/lib/pages";
import type { LiveData } from "@/lib/live";
import { outcome, type PipelineData } from "@/lib/pipeline";
import { enough, eps, type Menu } from "@/lib/shared";
import { stage, type Upload } from "@/lib/upload";

type Page = (typeof PAGES)[number];
type Pick = { value: number; tone?: Tone; show?: (n: number) => string; unit: string; fake?: boolean; pill?: { kind: "neutral" | "success" | "warning" | "error"; text: string } } | string;

/** Màu của những trang có chủ đề cố định. Trang không có ở đây thì màu nói kết quả, nên phải đọc được số mới có màu. */
const THEMES: Partial<Record<Page["href"], Tone>> = { "/upload/": "flow", "/live/": "model", "/timeline/": "people", "/admin/jobs/": "model", "/admin/pipeline/": "model", "/admin/models/": "model", "/admin/users/": "people", "/admin/orgs/": "people", "/admin/audit/": "people" };

/** Thẻ dẫn vào một trang; cả thẻ bấm được. */
function Way({ page, tone = THEMES[page.href], children }: { page: Page; tone?: Tone; children: React.ReactNode }) {
  return (
    <Card kind={tone && TONES[tone]} className="group relative flex h-full flex-col transition-colors hover:border-input has-[a:focus-visible]:outline-2 has-[a:focus-visible]:-outline-offset-4 has-[a:focus-visible]:outline-ring">
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-sm font-medium"><Link href={page.href} className="outline-none after:absolute after:inset-0 after:rounded-xl">{page.name}</Link></h2>
        <page.icon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground group-hover:text-foreground" />
      </div>
      {children}
    </Card>
  );
}

/** Số mới nhất của một trang, đọc một lần khi mở trang chính. Không đọc được thì nói vậy, không hiện 0. */
function Read<T>({ page, path, pick }: { page: Page; path: string; pick: (data: T) => Pick }) {
  const { data, error } = useGet<T>(path);
  const say = (text: string, busy = false) => <Way page={page} tone={THEMES[page.href] ?? (busy ? undefined : "flow")}><p role={busy ? "status" : undefined} className="note mt-4">{text}</p></Way>;
  if (error) return say("Chưa đọc được số của trang này.");
  if (!data) return say("Đang đọc số…", true);
  const got = pick(data);
  if (typeof got === "string") return say(got);
  return (
    <Way page={page} tone={got.tone}>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-2"><span className="value text-[1.75rem]"><Num value={got.value} show={got.show} /></span>{got.fake && <span className="relative z-1"><Origin of="simulated" /></span>}</p>
      <p className="note mt-1">{got.unit}</p>
      {got.pill && <div className="mt-auto pt-4"><Status kind={got.pill.kind}>{got.pill.text}</Status></div>}
    </Way>
  );
}

const uploads = (list: Upload[]): Pick => {
  if (!list.length) return "Bạn chưa tải ảnh nào trong 30 ngày qua.";
  const look = list.filter((u) => stage(u) === "look").length;
  const waiting = list.filter((u) => stage(u) === "wait").length;
  return { value: waiting, unit: "ảnh đang chờ", pill: look ? { kind: "warning", text: `${int(look)} ảnh cần xem lại` } : undefined };
};

const explore = (s: Summary): Pick => (s.used ? { value: s.used, tone: "good", unit: "ảnh đang dùng của đơn vị", pill: s.unknown ? { kind: "neutral", text: `${int(s.unknown)} ảnh chưa rõ có ROP hay không` } : undefined } : "Đơn vị chưa có ảnh nào.");

const live = (d: LiveData): Pick => ({ value: d.total.done, unit: `ảnh có dự đoán trong ${d.minutes.length} phút`, pill: d.total.failed ? { kind: "error", text: `${int(d.total.failed)} ảnh lỗi` } : undefined });

const drift = (d: DriftData): Pick => {
  if (!d.watched) return "Đơn vị chưa có số liệu so sánh.";
  const { kind, text } = status(d), days = staleDays(d);
  if (!d.windows.length) return text;          // chưa so được cửa sổ nào thì không có số để hiện
  return { value: d.alert.length, tone: verdict(kind), unit: `trên ${Object.keys(d.features).length} đặc trưng đang báo`, pill: days ? { kind: "neutral", text: `Số cũ: ${int(days)} ngày chưa so ảnh mới` } : { kind, text: kind === "warning" ? "Đang báo" : kind === "success" ? "Không báo" : "Chưa kết luận" } };
};

const shared = (m: Menu): Pick => ({ value: m.epsilon_remaining, tone: enough(m) ? "good" : "flow", show: eps, unit: `còn trên ${eps(m.epsilon_budget)} ε tháng này` });

const system = (d: SystemData): Pick => {
  const bad = troubled(d).length, ready = d.parts.filter((p) => p.state === "ok" || p.state === "set").length;
  const untried = d.parts.filter((p) => p.state === "set").length;
  return { value: ready, tone: alarm(bad, d.parts.every((p) => p.state === "ok")), unit: `trên ${d.parts.length} phần sẵn sàng`, pill: bad ? { kind: "warning", text: `${int(bad)} phần cần xem` } : untried ? { kind: "neutral", text: `${int(untried)} phần chưa thử` } : undefined };
};
const jobs = (d: JobsData): Pick => ({ value: d.total, unit: "job trong 7 ngày", fake: d.simulated > 0, pill: d.by_status.failed ? { kind: "error", text: `${int(d.by_status.failed)} job lỗi` } : undefined });
const data = (d: DataData): Pick => { const used = d.sources.reduce((n, s) => n + (s.by_status.ingested ?? 0), 0); return { value: used, tone: used ? "good" : "flow", unit: `ảnh đang dùng, từ ${int(d.sources.length)} nguồn` }; };
const pipeline = (d: PipelineData): Pick => (d.runs.length ? { value: d.total, unit: "lần chạy đã ghi", pill: outcome(d.runs[0]) } : "Chưa có lịch sử lần chạy nào.");
const models = (d: ModelsData): Pick => ({ value: d.models.length, unit: "mô hình đã đăng ký", fake: d.models.some((m) => m.simulated), pill: d.models.find((m) => m._id === d.active)?.simulated ? { kind: "warning", text: "Đang dùng bản giả lập" } : undefined });
const users = (d: UsersData): Pick => { const off = d.users.filter((u) => u.status === "disabled").length; return { value: d.users.filter((u) => u.status === "active").length, unit: "tài khoản đang dùng", fake: d.users.some((u) => u.simulated), pill: off ? { kind: "neutral", text: `${int(off)} tài khoản đã khóa` } : undefined }; };
const orgs = (d: OrgsData): Pick => { const off = d.orgs.filter((o) => o.status === "locked").length; return { value: d.orgs.length - off, unit: "đơn vị đang mở", fake: d.orgs.some((o) => o.simulated), pill: off ? { kind: "neutral", text: `${int(off)} đơn vị đã khóa` } : undefined }; };
const security = (d: SecurityData): Pick => {
  const bad = d.checks.filter((c) => c.state === "bad").length, warn = d.checks.filter((c) => c.state === "warn").length;
  return { value: d.checks.filter((c) => c.state === "ok").length, tone: alarm(bad + warn), unit: `trên ${d.checks.length} điều kiểm đạt`, fake: d.accounts.simulated > 0, pill: bad ? { kind: "error", text: `${int(bad)} điều cần sửa` } : warn ? { kind: "warning", text: `${int(warn)} điều nên xem` } : undefined };
};
const audit = (d: AuditData): Pick => ({ value: d.total, unit: "việc đã ghi", fake: d.simulated > 0 });

/** Trang không có số thì hiện mô tả; dòng thời gian không có số vì đọc danh sách bệnh nhân chỉ để đếm là mở dữ liệu khi chưa cần. */
export function Glance({ page, org }: { page: Page; org: string | null }) {
  const at = org && `/orgs/${encodeURIComponent(org)}`;
  switch (page.href) {
    case "/admin/system/": return <Read page={page} path="/admin/system" pick={system} />;
    case "/admin/jobs/": return <Read page={page} path="/admin/jobs?days=7" pick={jobs} />;
    case "/admin/data/": return <Read page={page} path="/admin/data" pick={data} />;
    case "/admin/pipeline/": return <Read page={page} path="/admin/pipeline" pick={pipeline} />;
    case "/admin/models/": return <Read page={page} path="/admin/models" pick={models} />;
    case "/admin/users/": return <Read page={page} path="/admin/users" pick={users} />;
    case "/admin/orgs/": return <Read page={page} path="/admin/orgs" pick={orgs} />;
    case "/admin/security/": return <Read page={page} path="/admin/security" pick={security} />;
    case "/admin/audit/": return <Read page={page} path="/admin/audit" pick={audit} />;
    case "/shared/": return <Read page={page} path="/stats/shared" pick={shared} />;
    case "/upload/": if (at) return <Read page={page} path="/uploads" pick={uploads} />; break;
    case "/explore/": if (at) return <Read page={page} path={`${at}/images/summary`} pick={explore} />; break;
    case "/live/": if (at) return <Read page={page} path={`${at}/live?minutes=15`} pick={live} />; break;
    case "/drift/": if (at) return <Read page={page} path={`${at}/drift`} pick={drift} />; break;
  }
  return <Way page={page}><p className="note mt-4">{page.about}</p></Way>;
}
