import { Circle, CircleCheck, CircleX, Hourglass, Info, LoaderCircle, TriangleAlert } from "lucide-react";
import { cn } from "cn";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";

/** `side`: bộ chọn áp dụng cho cả trang, nằm bên phải tiêu đề. */
export function PageHead({ title, about, back, side }: { title: string; about?: React.ReactNode; back?: React.ReactNode; side?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
      <div className="min-w-0">
        {back && <div className="mb-1.5 text-sm">{back}</div>}
        <h1>{title}</h1>
        {about && <p className="mt-1 text-muted-foreground">{about}</p>}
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

const SIGNS = { neutral: [Circle, "text-muted-foreground"], waiting: [Hourglass, "text-waiting"], success: [CircleCheck, "text-success"], warning: [TriangleAlert, "text-warning"], error: [CircleX, "text-error"] } as const;

/** Trạng thái viết ngắn: biểu tượng rồi tới chữ, không khung không nền. `busy`: việc đang chạy. */
export function Status({ kind = "neutral", busy = false, children }: { kind?: keyof typeof SIGNS; busy?: boolean; children: React.ReactNode }) {
  const [Sign, tone] = SIGNS[kind], Icon = busy ? LoaderCircle : Sign;
  return (
    <span data-slot="status" className="inline-flex max-w-full items-start gap-2 text-left align-top text-sm">
      <span className="flex h-[1.5em] shrink-0 items-center"><Icon aria-hidden="true" className={cn("size-4", busy && "animate-spin", tone)} /></span>
      <span className="min-w-0">{children}</span>
    </span>
  );
}

/** Khung của một nhóm nút chọn một. */
export const Segments = ({ className, ...props }: React.ComponentProps<"div">) => <div role="group" className={cn("flex w-fit max-w-full flex-wrap gap-1 rounded-lg bg-muted p-1", className)} {...props} />;

/** Hình của kết quả ROP, dùng chung với dòng thời gian: tròn là nhãn, vuông là dự đoán; đặc là có ROP, rỗng là không, nét đứt là chưa rõ. */
export const RopShape = ({ value, of }: { value: boolean | null; of: "label" | "prediction" }) => {
  const kind = cn("mark", of === "prediction" && "machine", value === null ? "unknown" : !value && "clear");
  return <svg width="16" height="16" aria-hidden="true" className="shrink-0">{of === "label" ? <circle cx="8" cy="8" r="6" className={kind} /> : <rect x="2" y="2" width="12" height="12" rx="2" className={kind} />}</svg>;
};

/** Kết quả ROP: hình rồi tới chữ. `null` là chưa rõ, có hình riêng để không lẫn với "Không ROP". */
export function Rop({ value, of, className, children }: { value: boolean | null; of: "label" | "prediction"; className?: string; children?: React.ReactNode }) {
  return (
    <span data-slot="rop" data-value={value === null ? "unknown" : value ? "rop" : "clear"} className={cn("inline-flex max-w-full items-center gap-2 font-medium", className)}>
      <RopShape value={value} of={of} /><span className="min-w-0">{children ?? (value === null ? "Chưa rõ" : value ? "Có ROP" : "Không ROP")}</span>
    </span>
  );
}

const ORIGINS = {
  simulated: ["Giả lập", "Không đến từ dữ liệu hay mô hình thật"],
  uncalibrated: ["Chưa hiệu chỉnh", "Điểm của mô hình chưa qua hiệu chỉnh xác suất"],
  unconfirmed: ["Chưa xác nhận", "Nhãn suy ra từ cách chia nhóm của bộ dữ liệu"],
  noisy: ["Có nhiễu", "Số đã thêm nhiễu để bảo vệ riêng tư"],
} as const;

/** Nguồn gốc của con số: chú thích bằng chữ, gạch chân chấm, đứng ngay sau con số trên cùng dòng. Trỏ vào thì hiện giải thích. */
export function Origin({ of }: { of: keyof typeof ORIGINS }) {
  return <span data-slot="origin" title={ORIGINS[of][1]} className="note cursor-help font-normal tracking-normal whitespace-nowrap lowercase underline decoration-dotted decoration-1 underline-offset-4">{ORIGINS[of][0]}</span>;
}

/** Khung chờ có kích thước gần với nội dung sẽ hiện. */
export function Loading({ className = "h-40", text = "Đang tải…" }: { className?: string; text?: string }) {
  return <div role="status"><span className="sr-only">{text}</span><Skeleton className={className} /></div>;
}

/** Một điều đã biết: tên ở trên, nội dung ở dưới. Đặt trong `dl`. */
export const Fact = ({ name, children }: { name: string; children: React.ReactNode }) => <div className="min-w-0"><dt className="name mb-0.5">{name}</dt><dd className="font-medium">{children}</dd></div>;
