import * as React from "react"
import { cn } from "cn"
import { PanelLeftIcon } from "lucide-react"
import { Slot } from "radix-ui"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"

const KEY = "rop.sidebar"
const SMALL = "(max-width: 767px)"

function useIsMobile() {
  return React.useSyncExternalStore(
    (changed) => {
      const q = window.matchMedia?.(SMALL)
      q?.addEventListener("change", changed)
      return () => q?.removeEventListener("change", changed)
    },
    () => window.matchMedia?.(SMALL).matches ?? false
  )
}

type Sidebar = { open: boolean; isMobile: boolean; openMobile: boolean; setOpenMobile: (open: boolean) => void; toggle: () => void }
const Context = React.createContext<Sidebar | null>(null)

function useSidebar() {
  const c = React.useContext(Context)
  if (!c) throw new Error("thiếu SidebarProvider")
  return c
}

const saved = () => { try { return localStorage.getItem(KEY) !== "closed" } catch { return true } }

/** Nhớ trạng thái mở hay thu gọn trên máy này. Ctrl+B đổi trạng thái. */
function SidebarProvider({ className, ...props }: React.ComponentProps<"div">) {
  const isMobile = useIsMobile()
  const [open, setOpen] = React.useState(saved)
  const [openMobile, setOpenMobile] = React.useState(false)
  const toggle = React.useCallback(() => {
    if (isMobile) return setOpenMobile((o) => !o)
    setOpen((o) => { try { localStorage.setItem(KEY, o ? "closed" : "open") } catch { /* không lưu được thì thôi */ } return !o })
  }, [isMobile])

  React.useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "b" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); toggle() } }
    window.addEventListener("keydown", key)
    return () => window.removeEventListener("keydown", key)
  }, [toggle])

  const value = React.useMemo(() => ({ open, isMobile, openMobile, setOpenMobile, toggle }), [open, isMobile, openMobile, toggle])
  return (
    <Context.Provider value={value}>
      <TooltipProvider delayDuration={0}>
        <div data-slot="sidebar-wrapper" className={cn("deep flex min-h-svh w-full [--sidebar-button:2.25rem] [--sidebar-width:17rem] pointer-coarse:[--sidebar-button:2.75rem]", className)} {...props} />
      </TooltipProvider>
    </Context.Provider>
  )
}

/** Thanh bên: thu còn cột biểu tượng trên màn hình rộng, trượt ra từ trái trên màn hình nhỏ. */
function Sidebar({ label, children }: { label: string; children: React.ReactNode }) {
  const { isMobile, open, openMobile, setOpenMobile } = useSidebar()
  if (isMobile) {
    return (
      <Sheet open={openMobile} onOpenChange={setOpenMobile}>
        <SheetContent data-slot="sidebar" className="float float-side border-0"><SheetTitle className="sr-only">{label}</SheetTitle>{children}</SheetContent>
      </Sheet>
    )
  }
  return (
    <aside data-slot="sidebar" aria-label={label} data-state={open ? "expanded" : "collapsed"} data-collapsible={open ? "" : "icon"} className="group peer hidden md:block">
      <div className="w-[calc(var(--sidebar-width)+2rem)] transition-[width] duration-200 ease-linear group-data-[collapsible=icon]:w-[calc(var(--sidebar-button)+3.5rem)]" />
      <div className="float float-side fixed inset-y-4 left-4 z-30 flex w-(--sidebar-width) flex-col overflow-hidden rounded-xl transition-[width] duration-200 ease-linear group-data-[collapsible=icon]:w-[calc(var(--sidebar-button)+1.5rem+2px)]">{children}</div>
    </aside>
  )
}

function SidebarTrigger({ className, ...props }: React.ComponentProps<typeof Button>) {
  const { toggle, isMobile, open, openMobile } = useSidebar()
  const name = isMobile ? "Mở menu" : open ? "Thu gọn menu" : "Mở rộng menu"
  return <Button data-slot="sidebar-trigger" variant="shell" size="icon" aria-label={name} title={`${name} (Ctrl+B)`} aria-haspopup={isMobile ? "dialog" : undefined} aria-expanded={isMobile ? openMobile : open} className={className} onClick={toggle} {...props}><PanelLeftIcon aria-hidden="true" /></Button>
}

/** Cột bên phải: thanh đầu trang rồi tới sân khấu. */
function SidebarInset({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="sidebar-inset" className={cn("relative flex w-full min-w-0 flex-1 flex-col px-3 pb-3 md:pr-4 md:pb-4 md:pl-0", className)} {...props} />
}

function SidebarHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="sidebar-header" className={cn("flex flex-col gap-2 p-3", className)} {...props} />
}

function SidebarFooter({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="sidebar-footer" className={cn("flex flex-col gap-2 p-3", className)} {...props} />
}

function SidebarContent({ className, ...props }: React.ComponentProps<"nav">) {
  return <nav data-slot="sidebar-content" className={cn("flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto [scrollbar-width:none] group-data-[collapsible=icon]:overflow-hidden", className)} {...props} />
}

function SidebarGroup({ label, children }: { label?: string; children: React.ReactNode }) {
  const id = React.useId()
  return (
    <div data-slot="sidebar-group" className="flex w-full min-w-0 flex-col px-3 py-1.5">
      {label && <div id={id} className="flex h-8 shrink-0 items-center px-2.5 text-xs font-medium whitespace-nowrap text-shell-muted transition-[margin,opacity] duration-200 ease-linear group-data-[collapsible=icon]:-mt-8 group-data-[collapsible=icon]:opacity-0">{label}</div>}
      <ul aria-labelledby={label ? id : undefined} className="flex w-full min-w-0 flex-col gap-1">{children}</ul>
    </div>
  )
}

/** `tip`: tên hiện ra khi thanh bên đang thu gọn. */
function SidebarMenuButton({ asChild = false, isActive = false, tip, className, ...props }: React.ComponentProps<"button"> & { asChild?: boolean; isActive?: boolean; tip: string }) {
  const Comp = asChild ? Slot.Root : "button"
  const { isMobile, open } = useSidebar()
  const [hint, setHint] = React.useState(false)
  return (
    <Tooltip open={hint && !open && !isMobile} onOpenChange={setHint}>
      <TooltipTrigger asChild>
        <Comp data-slot="sidebar-menu-button" data-active={isActive}
          className={cn(isActive && "nav-on","flex w-full items-center gap-2.5 overflow-hidden rounded-md px-2.5 py-2 text-left text-sm font-medium transition-[width,height,padding,background-color] duration-200 data-[active=false]:hover:bg-shell-foreground/12 pointer-coarse:min-h-11 group-data-[collapsible=icon]:size-(--sidebar-button)! group-data-[collapsible=icon]:min-h-0! group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:p-0! group-data-[collapsible=icon]:[&>:not(:first-child)]:hidden [&>span]:truncate [&>svg]:size-4 [&>svg]:shrink-0 h-9", className)} {...props} />
      </TooltipTrigger>
      <TooltipContent side="right" align="center">{tip}</TooltipContent>
    </Tooltip>
  )
}

export { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarHeader, SidebarInset, SidebarMenuButton, SidebarProvider, SidebarTrigger, useSidebar }
