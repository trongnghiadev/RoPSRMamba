"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Activity, Building2, CalendarDays, ChartColumn, Gauge, LogOut, Menu, Upload, UserRound } from "lucide-react";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { allowed, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

const ICONS = { "/upload/": Upload, "/live/": Activity, "/drift/": Gauge, "/timeline/": CalendarDays, "/shared/": ChartColumn };
const under = (path: string, href: string) => path.startsWith(href.slice(0, -1));

function Nav({ permissions, className, onPick }: { permissions: string[]; className?: string; onPick?: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Các trang" className={cn("flex gap-2", className)}>
      {PAGES.filter((p) => allowed(p.needs, permissions)).map((p) => {
        const Icon = ICONS[p.href];
        const on = under(path, p.href);
        return (
          <Link key={p.href} href={p.href} onClick={onPick} aria-current={on ? "page" : undefined}
            className={cn("flex h-11 items-center gap-2 rounded-full px-4 text-sm font-medium transition-colors duration-150", on ? "bg-nav text-nav-foreground" : "glass hover:bg-card")}>
            <Icon className="size-4 shrink-0" aria-hidden="true" />{p.name}
          </Link>
        );
      })}
    </nav>
  );
}

const Who = ({ icon: Icon, what, children }: { icon: typeof UserRound; what: string; children: string }) => (
  <span className="inline-flex items-center gap-1.5" title={what}><Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" /><span className="sr-only">{`${what}: `}</span>{children}</span>
);

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = usePathname();
  const [menu, setMenu] = useState(false);
  const width = cn("mx-auto w-full px-4 md:px-8", under(path, "/live/") ? "max-w-[1504px]" : "max-w-[1344px]");
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-full focus:bg-card focus:px-4 focus:py-2">Tới nội dung</a>
      <header className={cn(width, "flex flex-wrap items-center gap-x-4 gap-y-2 pt-4")}>
        {me && (
          <Sheet open={menu} onOpenChange={setMenu}>
            <SheetTrigger asChild><Button variant="ghost" size="icon" className="glass size-11 xl:hidden" aria-label="Mở menu"><Menu aria-hidden="true" className="!size-5" /></Button></SheetTrigger>
            <SheetContent><SheetTitle className="flex h-16 items-center px-6 text-xl font-semibold">ROP</SheetTitle><Nav permissions={me.permissions} className="flex-col px-4" onPick={() => setMenu(false)} /></SheetContent>
          </Sheet>
        )}
        <Link href="/" className="inline-flex min-h-11 items-center text-xl font-semibold tracking-tight">ROP</Link>
        {me && <Nav permissions={me.permissions} className="hidden flex-wrap xl:flex" />}
        {me && (
          <div className="ml-auto flex w-full min-w-0 items-center justify-end gap-2 text-sm sm:w-auto">
            <span className="glass flex min-h-11 min-w-0 flex-1 flex-wrap items-center gap-x-3 rounded-full px-4 [overflow-wrap:anywhere]">
              {me.org_id && <Who icon={Building2} what="Đơn vị">{me.org_id}</Who>}
              <Who icon={UserRound} what="Tài khoản">{me.id}</Who>
            </span>
            <Button variant="ghost" className="glass h-11" onClick={signOut}><LogOut aria-hidden="true" /><span className="max-sm:sr-only">Đăng xuất</span></Button>
          </div>
        )}
      </header>
      <main id="main" tabIndex={-1} className={cn(width, "flex-1 py-6 outline-none", under(path, "/live/") && "xl:py-3")}>{children}</main>
      <footer className={cn(width, "pt-1 pb-3")}><p className="note max-w-none">Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán.</p></footer>
    </div>
  );
}
