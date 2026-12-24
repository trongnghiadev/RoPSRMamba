"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ChartColumn, Activity, CalendarDays, Gauge, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Upload } from "lucide-react";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { allowed, IMAGE_PAGE, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

const ICONS = { "/upload/": Upload, "/live/": Activity, "/drift/": Gauge, "/timeline/": CalendarDays, "/shared/": ChartColumn };
const under = (path: string, href: string) => path.startsWith(href.slice(0, -1));

function Nav({ permissions, small = false, onPick }: { permissions: string[]; small?: boolean; onPick?: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Các trang" className="flex flex-col gap-1 p-3">
      {PAGES.filter((p) => allowed(p.needs, permissions)).map((p) => {
        const Icon = ICONS[p.href];
        const on = under(path, p.href);
        return (
          <Link key={p.href} href={p.href} onClick={onPick} aria-current={on ? "page" : undefined} title={small ? p.name : undefined}
            className={cn("flex h-11 items-center gap-3 rounded-md border-l-[3px] border-transparent px-3 text-sm font-medium transition-colors duration-150 hover:bg-accent hover:text-accent-foreground",
              on && "border-primary bg-secondary text-secondary-foreground")}>
            <Icon className="size-5 shrink-0" aria-hidden="true" /><span className={small ? "sr-only" : undefined}>{p.name}</span>
          </Link>
        );
      })}
    </nav>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = usePathname();
  const photo = under(path, IMAGE_PAGE.href);
  const [chosen, setChosen] = useState<boolean | null>(null);
  const [menu, setMenu] = useState(false);
  useEffect(() => setChosen(null), [photo]);
  const small = chosen ?? photo;          // trang xem ảnh nhường chỗ cho ảnh
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-card focus:px-3 focus:py-2">Tới nội dung</a>
      {me && (
        <aside className={cn("sticky top-0 hidden h-screen shrink-0 flex-col border-r bg-card lg:flex", small ? "w-18" : "w-64")}>
          <Link href="/" className="flex h-16 items-center border-b px-6 text-xl font-bold">ROP</Link>
          <Nav permissions={me.permissions} small={small} />
          <Button variant="ghost" className="mx-3 mt-auto mb-3 justify-start px-3" aria-expanded={!small} aria-label={small ? "Mở rộng menu" : "Thu gọn menu"} onClick={() => setChosen(!small)}>
            {small ? <PanelLeftOpen aria-hidden="true" className="!size-5" /> : <><PanelLeftClose aria-hidden="true" className="!size-5" />Thu gọn</>}
          </Button>
        </aside>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex min-h-16 flex-wrap items-center gap-x-4 gap-y-1 border-b bg-card px-4 py-2 md:px-8">
          {me && (
            <Sheet open={menu} onOpenChange={setMenu}>
              <SheetTrigger asChild><Button variant="ghost" size="icon" className="-ml-2 lg:hidden" aria-label="Mở menu"><Menu aria-hidden="true" className="!size-5" /></Button></SheetTrigger>
              <SheetContent><SheetTitle className="flex h-16 items-center border-b px-6 text-xl font-bold">ROP</SheetTitle><Nav permissions={me.permissions} onPick={() => setMenu(false)} /></SheetContent>
            </Sheet>
          )}
          <Link href="/" className={cn("inline-flex min-h-11 items-center text-xl font-bold", me && "lg:hidden")}>ROP</Link>
          {me && (
            <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-x-4 text-sm">
              {me.org_id && <span className="min-w-0 break-words"><span className="text-muted-foreground">Đơn vị</span> {me.org_id}</span>}
              <span className="min-w-0 break-words"><span className="text-muted-foreground">Tài khoản</span> {me.id}</span>
              <Button variant="ghost" onClick={signOut}><LogOut aria-hidden="true" />Đăng xuất</Button>
            </div>
          )}
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1280px] flex-1 px-4 py-6 outline-none md:px-8 md:py-8">{children}</main>
        <footer className="note border-t px-4 py-4 md:px-8">Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán.</footer>
      </div>
    </div>
  );
}
