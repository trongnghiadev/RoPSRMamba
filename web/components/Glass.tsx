"use client";
import { useEffect, useId, useLayoutEffect, useRef } from "react";
import { animate } from "motion/react";
import * as m from "motion/react-m";
import { cn } from "cn";
import { int } from "@/lib/format";

/** Hiện dần khi mở trang, lệch nhịp theo `turn`. */
const enter = (turn: number) => ({ initial: { opacity: 0, y: 14, scale: 0.95 }, animate: { opacity: 1, y: 0, scale: 1 }, transition: { duration: 0.5, delay: 0.1 + turn * 0.07, ease: [0.2, 0.8, 0.2, 1] as const } });

type CardProps = { turn?: number; kind?: string; flat?: boolean; className?: string; children: React.ReactNode } & Pick<React.ComponentProps<"section">, "aria-label" | "aria-labelledby">;

/** Thẻ của mọi trang. `kind` là chất liệu: `glass` hoặc `tile tile-…`. `flat`: khối lớn chứa bảng, biểu đồ hay biểu mẫu, không nổi lên khi trỏ vào. */
export function Card({ turn = 0, kind = "glass", flat = false, className, children, ...rest }: CardProps) {
  return (
    <m.section {...enter(turn)} {...(flat ? null : { whileHover: { y: -2, transition: { duration: 0.2 } } })} className={cn("min-w-0 rounded-xl", kind, flat ? "p-4 md:p-6" : "lift p-5 xl:p-4", className)} {...rest}>{children}</m.section>
  );
}

/** Tiêu đề của thẻ nhỏ. Khối lớn dùng `h2` thường. */
export const CardTitle = ({ className, children }: { className?: string; children: React.ReactNode }) => <h2 className={cn("mb-3 !text-base", className)}>{children}</h2>;

/** Một con số có tên. Đặt trong `dl`. */
export function Metric({ turn = 0, name, children }: { turn?: number; name: string; children: React.ReactNode }) {
  return (
    <m.div {...enter(turn)} className="glass min-w-0 rounded-xl p-5 xl:p-4">
      <dt className="text-sm font-medium">{name}</dt>
      <dd className="num mt-1 text-[1.75rem] leading-tight font-medium tracking-tight [&_small]:text-sm [&_small]:font-normal [&_small]:tracking-normal [&_small]:text-muted-foreground">{children}</dd>
    </m.div>
  );
}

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
        {part(value) > 0 && <path d={ARC} fill="none" stroke={`url(#${id})`} strokeWidth="10" strokeLinecap="round" pathLength={1} strokeDasharray={`${part(value)} 2`} className="transition-[stroke-dasharray] duration-700" />}
        {typeof mark === "number" && <path d="M8 104H26" stroke="var(--color-foreground)" strokeWidth="2.5" strokeLinecap="round" transform={`rotate(${part(mark) * 180} 104 104)`} />}
      </svg>
      <p className="absolute inset-x-0 bottom-0 mx-auto text-center text-[2.5rem] leading-none font-medium tracking-tight">{children}</p>
    </div>
  );
}

/** Con mắt vẽ bằng công thức, chỉ để trang trí. Nơi nào dùng cũng phải ghi "Hình minh họa" bên dưới. */
export function Eye({ className, children }: { className?: string; children?: React.ReactNode }) {
  return (
    <m.div aria-hidden="true" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.7, ease: [0.2, 0.8, 0.2, 1] }} className={cn("relative aspect-square w-full max-w-[410px]", className)}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/eye.webp" alt="" width={900} height={900} className="size-full" />
      {children}
    </m.div>
  );
}
