import { useLocation } from "@tanstack/react-router";
import { Eye, House } from "lucide-react";
import { Link } from "@/components/Link";
import { Sidebar, SidebarContent, SidebarGroup, SidebarHeader, SidebarMenuButton, useSidebar } from "@/components/ui/sidebar";
import { groups, isAt } from "@/lib/pages";
import type { Me } from "@/lib/session";

export function AppSidebar({ me }: { me: Me }) {
  const path = useLocation({ select: (l) => l.pathname });
  const { setOpenMobile } = useSidebar();
  const mine = groups(me.permissions);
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
        <Link href="/" onClick={() => setOpenMobile(false)} className="flex h-12 items-center gap-2.5 overflow-hidden rounded-md px-0.5 leading-tight">
          <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground pointer-coarse:size-10"><Eye className="size-4" /></span>
          <span className="grid min-w-0"><span className="font-semibold">ROP</span><span className="truncate text-xs text-muted-foreground">{me.org_id && <span className="sr-only">Đơn vị: </span>}{me.org_id ?? "Toàn hệ thống"}</span><span className="sr-only">, về trang chính</span></span>
        </Link>
      </SidebarHeader>
      <SidebarContent aria-label="Các trang">
        <SidebarGroup>{item("/", "Trang chính", House)}</SidebarGroup>
        {mine.map((g) => <SidebarGroup key={g.name} label={g.name}>{g.pages.map((p) => item(p.href, p.name, p.icon))}</SidebarGroup>)}
      </SidebarContent>
    </Sidebar>
  );
}
