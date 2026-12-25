import { useEffect, useLayoutEffect, useRef } from "react";
import { animate } from "motion/react";
import * as m from "motion/react-m";
import { cn } from "cn";
import type { LucideIcon } from "lucide-react";
import { int } from "@/lib/format";

/** Hiện dần khi mở trang trực tiếp, lệch nhịp theo `turn`. */
const enter = (turn: number) => ({ initial: { opacity: 0, y: 10 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.35, delay: turn * 0.04, ease: [0.2, 0.8, 0.2, 1] as const } });

type CardProps = { turn?: number; kind?: string; className?: string; children: React.ReactNode } & Pick<React.ComponentProps<"section">, "id" | "aria-label" | "aria-labelledby">;

/** Năm màu của thẻ, xếp thành cặp đối nhau: chưa xong (`flow`) và đã làm (`model`), hỏng (`alert`) và ổn (`good`), máy (`model`) và người (`people`). Không màu nào nói về kết quả ROP. */
export const TONES = { model: "tile tile-ocean", flow: "tile tile-sand", good: "tile tile-kelp", alert: "tile tile-coral", people: "tile tile-deep" } as const;
export type Tone = keyof typeof TONES;
/** Màu của số đếm lỗi hoặc cảnh báo. `known`: đã có gì để kiểm chưa; chưa có thì 0 lỗi không có nghĩa là ổn. */
export const alarm = (n: number, known = true): Tone => (n > 0 ? "alert" : known ? "good" : "flow");
/** Màu của một kết luận. */
export const verdict = (kind: "warning" | "success" | "neutral"): Tone => (kind === "neutral" ? "flow" : alarm(kind === "warning" ? 1 : 0));

/** Thẻ của mọi trang: nền trắng, viền mảnh. `kind`: chất liệu khác, là `glass` hoặc một màu trong `TONES`. `turn`: thứ tự hiện ra, chỉ dùng ở trang trực tiếp. */
export function Card({ turn, kind, className, children, ...rest }: CardProps) {
  const look = cn("min-w-0 rounded-xl p-4 sm:p-6", kind ?? "border bg-card text-card-foreground shadow-card", className);
  return turn === undefined ? <section data-slot="card" className={look} {...rest}>{children}</section> : <m.section data-slot="card" {...enter(turn)} className={look} {...rest}>{children}</m.section>;
}

/** Đầu thẻ: tiêu đề, một câu giải thích ngay dưới, và bộ chọn hay liên kết ở bên phải. */
export function CardHead({ id, title, about, side, className }: { id?: string; title: React.ReactNode; about?: React.ReactNode; side?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("mb-6 flex flex-wrap items-start justify-between gap-x-6 gap-y-3", className)}>
      <div className="min-w-0"><h2 id={id}>{title}</h2>{about && <p className="note mt-1">{about}</p>}</div>
      {side}
    </div>
  );
}

/** Thẻ một con số: tên và biểu tượng mờ, số, đơn vị hay giải thích, rồi trạng thái. `mark`: nguồn gốc của số, đứng ngay sau số. `tone`: chủ đề của số. */
export function Stat({ name, icon: Icon, value, mark, unit, tone, className, children }: { name: React.ReactNode; icon?: LucideIcon; value: React.ReactNode; mark?: React.ReactNode; unit: React.ReactNode; tone: Tone; className?: string; children?: React.ReactNode }) {
  return (
    <Card kind={TONES[tone]} className={cn("flex flex-col", className)}>
      <div className="flex items-start justify-between gap-3"><h2 className="text-sm font-medium">{name}</h2>{Icon && <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}</div>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-2"><span className="num value text-[1.75rem] [overflow-wrap:anywhere]">{value}</span>{mark}</p>
      <p className="note mt-1">{unit}</p>
      {children && <div className="mt-auto pt-4">{children}</div>}
    </Card>
  );
}

/** Lưới của các thẻ ngang hàng: mọi cột rộng bằng nhau, hàng cuối thiếu thẻ thì để trống chứ không kéo giãn. */
export const Grid = ({ className, ...props }: React.ComponentProps<"div">) => <div className={cn("grid gap-4 *:min-w-0 grid-cols-[repeat(auto-fit,minmax(min(100%,15.5rem),1fr))]", className)} {...props} />;

/** Biểu tượng hoặc hai chữ đại diện trong ô vuông bo góc. Chỉ để trang trí. */
export const Chip = ({ className, children }: { className?: string; children: React.ReactNode }) => <span aria-hidden="true" className={cn("grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-foreground [&_svg]:size-4", className)}>{children}</span>;

/** Danh sách các dòng cách nhau bằng đường kẻ mảnh. */
export const Rows = ({ className, ...props }: React.ComponentProps<"ul">) => <ul className={cn("divide-y *:py-4 *:first:pt-0 *:last:pb-0", className)} {...props} />;

/** Số đổi mượt giữa hai lần đọc API. Chỉ chạy giữa hai số thật, không tự dao động, và lần đầu hiện ngay. */
export function Num({ value, show = int, still = false }: { value: number; show?: (n: number) => string; still?: boolean }) {
  const el = useRef<HTMLSpanElement>(null);
  const last = useRef(value);
  const write = useRef(show);
  useEffect(() => { write.current = show; });
  useLayoutEffect(() => {
    const from = last.current;
    last.current = value;
    const put = (n: number) => { if (el.current) el.current.textContent = write.current(n); };
    if (from === value || still || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return put(value);
    put(from);
    const run = animate(from, value, { duration: 0.6, ease: "easeOut", onUpdate: put, onComplete: () => put(value) });
    return () => run.stop();
  }, [value, still]);
  return <span ref={el} className="num">{show(value)}</span>;
}

const ARC = "M16 104A88 88 0 0 1 192 104";

/** Nửa vòng tròn từ 0 tới `top`, số lớn nằm trong lòng. `mark`: vạch ngưỡng trên cùng thang. */
export function Dial({ value, top, label, mark, children }: { value: number; top: number; label: string; mark?: number; children: React.ReactNode }) {
  const part = (v: number) => (top > 0 ? Math.min(1, Math.max(0, v / top)) : 0);
  return (
    <div className="relative">
      <svg viewBox="0 0 208 114" role="img" aria-label={label} className="mx-auto block w-full max-w-60">
        <path d="M4 104A100 100 0 0 1 204 104" fill="none" stroke="var(--color-border)" strokeWidth="1.5" strokeDasharray="1 7.7" strokeLinecap="round" />
        <path d={ARC} fill="none" stroke="var(--color-border)" strokeWidth="9" strokeLinecap="round" />
        {part(value) > 0 && <path d={ARC} fill="none" stroke="var(--color-chart-1)" strokeWidth="9" strokeLinecap="round" pathLength={1} strokeDasharray={`${part(value)} 2`} className="arc-in transition-[stroke-dasharray] duration-700" />}
        {typeof mark === "number" && <path d="M8 104H26" stroke="var(--color-foreground)" strokeWidth="2.5" strokeLinecap="round" transform={`rotate(${part(mark) * 180} 104 104)`} />}
      </svg>
      <p className="absolute inset-x-0 bottom-0 mx-auto text-center value text-[2.5rem] !leading-none">{children}</p>
    </div>
  );
}

/** Thanh từ 0 tới `top`. `spend`: phần cuối của giá trị sẽ mất đi nếu làm việc đang xem trước, vẽ sọc. */
export function Meter({ value, top, spend = 0, label }: { value: number; top: number; spend?: number; label: string }) {
  const part = (v: number) => `${top > 0 ? Math.min(1, Math.max(0, v / top)) * 100 : 0}%`;
  return (
    <div role="img" aria-label={label} className="relative h-2 overflow-hidden rounded-full bg-border">
      <div className="grow-x h-full bg-chart-1 transition-[width] duration-700" style={{ width: part(value) }} />
      <div className="spend absolute inset-y-0 transition-[left,width] duration-300" style={{ left: part(value - Math.min(spend, value)), width: part(Math.min(spend, value)) }} />
    </div>
  );
}

/** Con mắt nhìn thẳng, vẽ bằng công thức, chỉ để trang trí. Nơi nào dùng cũng phải ghi "Hình minh họa" bên dưới. */
export function Eye({ className, children }: { className?: string; children?: React.ReactNode }) {
  return (
    <m.div aria-hidden="true" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.7, ease: [0.2, 0.8, 0.2, 1] }} className={cn("relative aspect-square w-full max-w-[410px]", className)}>
      <img src="/eye.webp" alt="" width={900} height={900} className="size-full" />
      {children}
    </m.div>
  );
}
