import { CircleCheck, CircleX, Info, LoaderCircle, TriangleAlert } from "lucide-react";
import { cn } from "cn";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

/** `side`: bộ chọn áp dụng cho cả trang, nằm bên phải tiêu đề. */
export function PageHead({ title, about, back, side }: { title: string; about?: React.ReactNode; back?: React.ReactNode; side?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
      <div className="min-w-0">
        {back && <div className="mb-1.5 text-sm">{back}</div>}
        <h1>{title}</h1>
        {about && <p className="note mt-1.5 !text-base">{about}</p>}
      </div>
      {side}
    </div>
  );
}

const ICONS = { neutral: Info, success: CircleCheck, warning: TriangleAlert, error: CircleX };

/** Trạng thái của hệ thống, đặt cạnh phần bị ảnh hưởng. Không dùng cho kết quả ROP. */
export function Notice({ kind = "neutral", className, children }: { kind?: keyof typeof ICONS; className?: string; children: React.ReactNode }) {
  const Icon = ICONS[kind];
  return <Alert variant={kind} className={className}><Icon aria-hidden="true" /><div className="min-w-0">{children}</div></Alert>;
}

const TONES = { neutral: "bg-secondary text-secondary-foreground", success: "bg-success-soft text-success", warning: "bg-warning-soft text-warning", error: "bg-error-soft text-error" };

/** Trạng thái viết ngắn trong một viên màu, có biểu tượng đi kèm. `busy`: việc đang chạy. */
export function Pill({ kind = "neutral", busy = false, children }: { kind?: keyof typeof ICONS; busy?: boolean; children: React.ReactNode }) {
  const Icon = busy ? LoaderCircle : ICONS[kind];
  return <span className={cn("inline-flex w-fit max-w-full items-start gap-1.5 rounded-lg px-2.5 py-1 text-left text-xs leading-snug font-semibold", TONES[kind])}><Icon aria-hidden="true" className={cn("mt-px size-4 shrink-0", busy && "animate-spin")} /><span className="min-w-0">{children}</span></span>;
}

/** Khung của một nhóm nút chọn một. */
export const Segments = ({ className, ...props }: React.ComponentProps<"div">) => <div role="group" className={cn("solid flex w-fit max-w-full flex-wrap gap-1 rounded-3xl bg-muted p-1 text-foreground", className)} {...props} />;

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

/** Một điều đã biết: tên ở trên, nội dung ở dưới. Đặt trong `dl`. */
export const Fact = ({ name, children }: { name: string; children: React.ReactNode }) => <div className="inset min-w-0 rounded-lg px-4 py-3"><dt className="name mb-1">{name}</dt><dd className="font-medium">{children}</dd></div>;
