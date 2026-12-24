import { useLocation } from "@tanstack/react-router";
import { Building2, ChevronsUpDown, House, LogOut, UserRound } from "lucide-react";
import { Link } from "@/components/Link";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarHeader, SidebarMenuButton, useSidebar } from "@/components/ui/sidebar";
import { groups, isAt } from "@/lib/pages";
import type { Me } from "@/lib/session";

const Mark = ({ children }: { children: React.ReactNode }) => <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-md bg-primary text-primary-foreground [&_svg]:size-4">{children}</span>;

export function AppSidebar({ me, signOut }: { me: Me; signOut: () => void }) {
  const path = useLocation({ select: (l) => l.pathname });
  const { setOpenMobile, isMobile } = useSidebar();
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
        <div className="flex h-12 items-center gap-2 overflow-hidden p-2 text-sm leading-tight group-data-[collapsible=icon]:p-0" title={me.org_id ? `Đơn vị: ${me.org_id}` : undefined}>
          <Mark><Building2 /></Mark>
          <div className="grid min-w-0"><span className="font-semibold">ROP</span><span className="truncate text-xs text-muted-foreground">{me.org_id ? <><span className="sr-only">Đơn vị: </span>{me.org_id}</> : "Không thuộc đơn vị nào"}</span></div>
        </div>
      </SidebarHeader>
      <SidebarContent aria-label="Các trang">
        <SidebarGroup>{item("/", "Trang chính", House)}</SidebarGroup>
        {groups(me.permissions).map((g) => <SidebarGroup key={g.name} label={g.name}>{g.pages.map((p) => item(p.href, p.name, p.icon))}</SidebarGroup>)}
      </SidebarContent>
      <SidebarFooter>
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <SidebarMenuButton tall tip={`Tài khoản ${me.id}`} aria-label={`Tài khoản ${me.id}`} className="data-[state=open]:bg-sidebar-accent">
              <Mark><UserRound /></Mark><span className="flex-1 font-medium">{me.id}</span><ChevronsUpDown aria-hidden="true" className="text-muted-foreground" />
            </SidebarMenuButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent side={isMobile ? "top" : "right"} align="end" className="min-w-56">
            <DropdownMenuLabel><span className="block font-medium [overflow-wrap:anywhere]">{me.id}</span><span className="text-xs text-muted-foreground">Tài khoản mô phỏng</span></DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={signOut}><LogOut aria-hidden="true" />Đăng xuất</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarFooter>
    </Sidebar>
  );
}
