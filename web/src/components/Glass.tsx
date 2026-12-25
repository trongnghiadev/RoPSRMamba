import { useEffect, useId, useLayoutEffect, useRef } from "react";
import { animate } from "motion/react";
import * as m from "motion/react-m";
import { cn } from "cn";
import { int } from "@/lib/format";

/** Hiện dần khi mở trang, lệch nhịp theo `turn`. */
const enter = (turn: number) => ({ initial: { opacity: 0, y: 18 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.5, delay: 0.08 + turn * 0.065, ease: [0.2, 0.8, 0.2, 1] as const } });

type CardProps = { turn?: number; kind?: string; flat?: boolean; className?: string; children: React.ReactNode } & Pick<React.ComponentProps<"section">, "aria-label" | "aria-labelledby">;

/** Thẻ của mọi trang. `kind` là chất liệu: `panel`; ở trang trực tiếp là `glass`, `tile tile-…`; hoặc nền màu trạng thái. `flat`: khối lớn chứa bảng, biểu đồ hay biểu mẫu, không nổi lên khi trỏ vào. */
export function Card({ turn = 0, kind = "panel", flat = false, className, children, ...rest }: CardProps) {
  return (
    <m.section {...enter(turn)} {...(flat ? null : { whileHover: { y: -4, transition: { duration: 0.2 } } })} className={cn("min-w-0 rounded-xl", kind, flat ? "p-4 lg:p-6" : "lift p-4 lg:p-5", className)} {...rest}>{children}</m.section>
  );
}

/** Tiêu đề của thẻ nhỏ. Khối lớn dùng `h2` thường. */
export const CardTitle = ({ className, children }: { className?: string; children: React.ReactNode }) => <h2 className={cn("mb-3", className)}>{children}</h2>;

/** Biểu tượng trong vòng tròn sáng, mở đầu một thẻ hay một dòng. Chỉ để trang trí. */
export const Chip = ({ className, children }: { className?: string; children: React.ReactNode }) => <span aria-hidden="true" className={cn("chip size-10 [&_svg]:size-[1.125rem]", className)}>{children}</span>;

/** Ô nhỏ trong thẻ: tên ở trên, con số ở dưới. Đặt trong `dl`. */
export const Mini = ({ name, children }: { name: string; children: React.ReactNode }) => <div className="inset min-w-0 rounded-lg px-4 py-3"><dt className="name">{name}</dt><dd className="num value mt-1 text-2xl">{children}</dd></div>;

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
  const id = useId();
  const part = (v: number) => (top > 0 ? Math.min(1, Math.max(0, v / top)) : 0);
  return (
    <div className="relative">
      <svg viewBox="0 0 208 114" role="img" aria-label={label} className="mx-auto block w-full max-w-60">
        <defs><linearGradient id={id} x1="0" x2="1" y1="0" y2="0"><stop offset="0" stopColor="var(--color-cyan-1)" /><stop offset="1" stopColor="var(--color-cyan-2)" /></linearGradient></defs>
        <path d="M4 104A100 100 0 0 1 204 104" fill="none" stroke="var(--color-input)" strokeWidth="1.5" strokeDasharray="1 7.7" strokeLinecap="round" />
        <path d={ARC} fill="none" stroke="var(--color-border)" strokeWidth="10" strokeLinecap="round" />
        {part(value) > 0 && <path d={ARC} fill="none" stroke={`url(#${id})`} strokeWidth="10" strokeLinecap="round" pathLength={1} strokeDasharray={`${part(value)} 2`} className="arc-in transition-[stroke-dasharray] duration-700" />}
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
    <div role="img" aria-label={label} className="relative h-3 overflow-hidden rounded-full border border-input bg-card">
      <div className="part-cyan grow-x h-full transition-[width] duration-700" style={{ width: part(value) }} />
      <div className="spend absolute inset-y-0 transition-[left,width] duration-300" style={{ left: part(value - Math.min(spend, value)), width: part(Math.min(spend, value)) }} />
    </div>
  );
}

/** Con mắt vẽ bằng công thức, chỉ để trang trí. Nơi nào dùng cũng phải ghi "Hình minh họa" bên dưới. */
export function Eye({ className, children }: { className?: string; children?: React.ReactNode }) {
  return (
    <m.div aria-hidden="true" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.7, ease: [0.2, 0.8, 0.2, 1] }} className={cn("relative aspect-square w-full max-w-[410px]", className)}>
      <img src="/eye.webp" alt="" width={900} height={900} className="size-full" />
      {children}
    </m.div>
  );
}
