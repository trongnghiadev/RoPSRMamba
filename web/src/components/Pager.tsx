import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { int } from "@/lib/format";

/** Các trang được nêu số: đầu, cuối, trang đang xem và hai trang cạnh nó. `null` là chỗ bỏ bớt. */
export function pageNumbers(page: number, last: number): (number | null)[] {
  const near = [...new Set([0, page - 1, page, page + 1, last])].filter((n) => n >= 0 && n <= last).sort((a, b) => a - b);
  return near.flatMap((n, i) => { const gap = i ? n - near[i - 1] : 1; return gap === 1 ? [n] : gap === 2 ? [n - 1, n] : [null, n]; });
}

/** Chân của bảng nhiều trang. Hai nút đầu và cuối dùng `aria-disabled` thay cho `disabled`, để người dùng bàn phím không mất chỗ. Trang đếm từ 0. `label`: tên của bảng. */
export function Pager({ label, page, last, text, go }: { label: string; page: number; last: number; text: string; go: (page: number) => void }) {
  const END = "aria-disabled:cursor-default aria-disabled:opacity-50";
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
      <p className="note num" aria-live="polite">{text}</p>
      <nav aria-label={`Chuyển trang: ${label}`} className="flex flex-wrap items-center gap-1.5">
        <Button variant="outline" size="icon" className={`size-8 ${END}`} aria-label="Trang trước" aria-disabled={page === 0} onClick={() => page > 0 && go(page - 1)}><ChevronLeft aria-hidden="true" /></Button>
        {pageNumbers(page, last).map((n, i) => n === null ? <span key={`gap${i}`} aria-hidden="true" className="w-5 text-center text-muted-foreground">…</span>
          : <Button key={n} variant={n === page ? "default" : "outline"} size="icon" className="num size-8" aria-label={`Trang ${int(n + 1)}`} aria-current={n === page ? "page" : undefined} onClick={() => go(n)}>{int(n + 1)}</Button>)}
        <Button variant="outline" size="icon" className={`size-8 ${END}`} aria-label="Trang sau" aria-disabled={page >= last} onClick={() => page < last && go(page + 1)}><ChevronRight aria-hidden="true" /></Button>
      </nav>
    </div>
  );
}
