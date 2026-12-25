import { useLocation } from "@tanstack/react-router";
import { Building2, House } from "lucide-react";
import { Link } from "@/components/Link";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarHeader, SidebarMenuButton, useSidebar } from "@/components/ui/sidebar";
import { groups, isAt, PAGES } from "@/lib/pages";
import type { Me } from "@/lib/session";

export function AppSidebar({ me }: { me: Me }) {
  const path = useLocation({ select: (l) => l.pathname });
  const { setOpenMobile } = useSidebar();
  const mine = groups(me.permissions), count = mine.reduce((n, g) => n + g.pages.length, 0);
  const item = (href: string, name: string, Icon: typeof House) => {
    const on = isAt(href, path);
    return (
      <li key={href}>
        <SidebarMenuButton asChild isActive={on} tip={name}>
          <Link href={href} aria-current={on ? "page" : undefined} onClick={() => setOpenMobile(false)}><Icon aria-hidden="true" /><span>{name}</span></Link>
        </SidebarMenuButton>
      </li>
    );
  };
  return (
    <Sidebar label="Menu">
      <SidebarHeader>
        <div className="flex h-11 items-center gap-2.5 overflow-hidden text-sm leading-tight" title={me.org_id ? `Đơn vị: ${me.org_id}` : undefined}>
          <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-md border border-shell-foreground/30 bg-shell-foreground/12 pointer-coarse:size-11"><Building2 className="size-4" /></span>
          <div className="grid min-w-0"><span className="text-base font-semibold">ROP</span><span className="truncate text-xs text-shell-muted">{me.org_id ? <><span className="sr-only">Đơn vị: </span>{me.org_id}</> : "Không thuộc đơn vị nào"}</span></div>
        </div>
      </SidebarHeader>
      <SidebarContent aria-label="Các trang">
        <SidebarGroup>{item("/", "Trang chính", House)}</SidebarGroup>
        {mine.map((g) => <SidebarGroup key={g.name} label={g.name}>{g.pages.map((p) => item(p.href, p.name, p.icon))}</SidebarGroup>)}
      </SidebarContent>
      <SidebarFooter className="group-data-[collapsible=icon]:hidden">
        <div className="rounded-lg border border-shell-foreground/20 bg-ink/25 p-3 text-xs whitespace-nowrap">
          <p className="flex justify-between gap-2"><span className="font-medium">Quyền của bạn</span><span className="num text-shell-muted">{count} trên {PAGES.length} trang</span></p>
          <div aria-hidden="true" className="mt-2 h-1 overflow-hidden rounded-full bg-shell-foreground/25"><div className="h-full rounded-full bg-shell-foreground" style={{ width: `${(count / PAGES.length) * 100}%` }} /></div>
        </div>
      </SidebarFooter>
    </Sidebar>
  );
}
