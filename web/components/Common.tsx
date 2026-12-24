import { CircleCheck, CircleX, Info, TriangleAlert } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

export function PageHead({ title, about, back }: { title: string; about?: React.ReactNode; back?: React.ReactNode }) {
  return (
    <div className="mb-6">
      {back && <div className="mb-2 text-sm">{back}</div>}
      <h1>{title}</h1>
      {about && <p className="mt-2 text-muted-foreground">{about}</p>}
    </div>
  );
}

const ICONS = { neutral: Info, success: CircleCheck, warning: TriangleAlert, error: CircleX };

/** Trạng thái của hệ thống, đặt cạnh phần bị ảnh hưởng. Không dùng cho kết quả ROP. */
export function Notice({ kind = "neutral", className, children }: { kind?: keyof typeof ICONS; className?: string; children: React.ReactNode }) {
  const Icon = ICONS[kind];
  return <Alert variant={kind} className={className}><Icon aria-hidden="true" /><div className="min-w-0">{children}</div></Alert>;
}

/** Nhãn hoặc dự đoán. `null` là chưa rõ, có hình riêng để không lẫn với "Không ROP". */
export function RopBadge({ value, children }: { value: boolean | null; children?: React.ReactNode }) {
  return <Badge variant={value === null ? "unknown" : value ? "rop" : "clear"}>{children ?? (value === null ? "Chưa rõ" : value ? "Có ROP" : "Không ROP")}</Badge>;
}

const ORIGINS = {
  simulated: ["Giả lập", "Không đến từ dữ liệu hay mô hình thật"],
  uncalibrated: ["Chưa hiệu chỉnh", "Điểm của mô hình chưa qua hiệu chỉnh xác suất"],
  unconfirmed: ["Chưa xác nhận", "Nhãn suy ra từ cách chia nhóm của bộ dữ liệu"],
  noisy: ["Có nhiễu", "Số đã thêm nhiễu để bảo vệ riêng tư"],
} as const;

/** Nguồn gốc của con số, đặt ngay cạnh con số đó. */
export function Origin({ of }: { of: keyof typeof ORIGINS }) {
  return <Badge variant="origin" title={ORIGINS[of][1]}>{ORIGINS[of][0]}</Badge>;
}

/** Khung chờ có kích thước gần với nội dung sẽ hiện. */
export function Loading({ className = "h-40", text = "Đang tải…" }: { className?: string; text?: string }) {
  return <div role="status"><span className="sr-only">{text}</span><Skeleton className={className} /></div>;
}

export function Metric({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="note">{name}</dt>
      <dd className="num mt-1 text-2xl leading-[1.3] font-semibold [&_small]:text-sm [&_small]:font-normal [&_small]:text-muted-foreground">{children}</dd>
    </div>
  );
}
