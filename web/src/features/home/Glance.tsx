import { Pill } from "@/components/Common";
import { Num } from "@/components/Glass";
import { type DriftData, staleDays, status } from "@/lib/drift";
import { int } from "@/lib/format";
import { useGet } from "@/lib/image";
import type { LiveData } from "@/lib/live";
import { eps, type Menu } from "@/lib/shared";
import { stage, type Upload } from "@/lib/upload";

type Pick = { value: number; show?: (n: number) => string; unit: string; pill?: { kind: "neutral" | "success" | "warning" | "error"; text: string } } | string;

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
        <p className="value text-[2.5rem]"><Num value={got.value} show={got.show} /></p>
        <p className="note mt-1">{got.unit}</p>
      </div>
      {got.pill && <div className="mt-auto"><Pill kind={got.pill.kind}>{got.pill.text}</Pill></div>}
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

/** Trang có số thì hiện số, không thì hiện mô tả. Dòng thời gian không có số: đọc danh sách bệnh nhân chỉ để đếm là mở dữ liệu khi chưa cần. */
export function Glance({ href, org, about }: { href: string; org: string | null; about: string }) {
  const at = org && `/orgs/${encodeURIComponent(org)}`;
  if (href === "/shared/") return <Read path="/stats/shared" pick={shared} />;
  if (at && href === "/upload/") return <Read path="/uploads" pick={uploads} />;
  if (at && href === "/live/") return <Read path={`${at}/live?minutes=15`} pick={live} />;
  if (at && href === "/drift/") return <Read path={`${at}/drift`} pick={drift} />;
  return <p className="note">{about}</p>;
}
