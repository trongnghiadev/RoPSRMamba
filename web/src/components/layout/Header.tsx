import { useEffect, useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { ChevronDown, House, LogOut, Monitor, Moon, SearchIcon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { initials } from "@/lib/format";
import { groups } from "@/lib/pages";
import type { Me } from "@/lib/session";
import { setTheme, type Theme, THEMES, useTheme } from "@/lib/theme";

const ICONS = { light: Sun, dark: Moon, system: Monitor };
const EACH = Object.keys(THEMES) as Theme[];

export function ThemeSwitch() {
  const theme = useTheme();
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button variant="shell" size="icon" aria-label="Đổi nền sáng hoặc tối">
          <Sun aria-hidden="true" className="scale-100 rotate-0 transition-transform dark:scale-0 dark:-rotate-90" />
          <Moon aria-hidden="true" className="absolute scale-0 rotate-90 transition-transform dark:scale-100 dark:rotate-0" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuRadioGroup value={theme} onValueChange={(t) => setTheme(t as Theme)}>
          {EACH.map((t) => { const Icon = ICONS[t]; return <DropdownMenuRadioItem key={t} value={t}><Icon aria-hidden="true" />{THEMES[t]}</DropdownMenuRadioItem>; })}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Tên tài khoản ở góc phải; bấm vào để đăng xuất. */
export function Account({ me, signOut }: { me: Me; signOut: () => void }) {
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" aria-label={`Tài khoản ${me.id}`} className="h-11 gap-2.5 px-1 text-left hover:bg-shell-foreground/12 hover:text-shell-foreground data-[state=open]:bg-shell-foreground/12 lg:pr-3">
          <span aria-hidden="true" className="grid size-9 place-items-center rounded-full bg-nav-edge text-xs font-semibold text-ink uppercase">{initials(me.id)}</span>
          <span className="grid max-w-40 leading-tight max-lg:hidden"><span className="truncate">{me.id}</span><span className="text-xs font-normal text-shell-muted">Tài khoản mô phỏng</span></span>
          <ChevronDown aria-hidden="true" className="max-lg:hidden" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-56">
        <DropdownMenuLabel><span className="block font-medium [overflow-wrap:anywhere]">{me.id}</span><span className="text-xs text-muted-foreground">Tài khoản mô phỏng</span></DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={signOut}><LogOut aria-hidden="true" />Đăng xuất</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Gõ "tai anh" cũng ra "Tải ảnh". */
const plain = (s: string) => [s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D")];
const mac = /Mac|iPhone|iPad/.test(navigator.platform);

/** Tìm nhanh bằng Ctrl+K: mở một trang hoặc đổi nền mà không cần chuột. */
export function QuickSearch({ me, signOut }: { me: Me; signOut: () => void }) {
  const [open, setOpen] = useState(false);
  const go = useNavigate();
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "k" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); setOpen((o) => !o); } };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const run = (f: () => unknown) => () => { setOpen(false); f(); };
  return (
    <>
      <Button variant="shell" onClick={() => setOpen(true)} aria-keyshortcuts="Control+K Meta+K" className="min-w-0 flex-1 justify-start px-4 font-normal text-shell-muted sm:max-w-md">
        <SearchIcon aria-hidden="true" />Tìm trang
        <kbd aria-hidden="true" className="ml-auto hidden rounded-full border border-shell-foreground/30 px-2 font-sans text-xs lg:block">{mac ? "⌘K" : "Ctrl K"}</kbd>
      </Button>
      <CommandDialog title="Tìm nhanh" open={open} onOpenChange={setOpen}>
        <CommandInput placeholder="Gõ tên trang hoặc thao tác" />
        <CommandList>
          <CommandEmpty>Không có trang hay thao tác nào khớp.</CommandEmpty>
          <CommandGroup heading="Bắt đầu"><CommandItem keywords={plain("Trang chính")} onSelect={run(() => go({ to: "/" }))}><House aria-hidden="true" />Trang chính</CommandItem></CommandGroup>
          {groups(me.permissions).map((g) => (
            <CommandGroup key={g.name} heading={g.name}>{g.pages.map((p) => <CommandItem key={p.href} keywords={plain(p.name)} onSelect={run(() => go({ to: p.href }))}><p.icon aria-hidden="true" />{p.name}</CommandItem>)}</CommandGroup>
          ))}
          <CommandGroup heading="Giao diện">{EACH.map((t) => { const Icon = ICONS[t]; return <CommandItem key={t} keywords={plain(THEMES[t])} onSelect={run(() => setTheme(t))}><Icon aria-hidden="true" />{THEMES[t]}</CommandItem>; })}</CommandGroup>
          <CommandGroup heading="Tài khoản"><CommandItem keywords={plain("Đăng xuất")} onSelect={run(signOut)}><LogOut aria-hidden="true" />Đăng xuất</CommandItem></CommandGroup>
        </CommandList>
      </CommandDialog>
    </>
  );
}
