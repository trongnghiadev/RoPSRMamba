import { useEffect, useRef } from "react";
import { useLocation } from "@tanstack/react-router";
import { Eye } from "lucide-react";
import { domAnimation, LazyMotion, MotionConfig } from "motion/react";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { Account, QuickSearch, ThemeSwitch } from "@/components/layout/Header";
import { Link } from "@/components/Link";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { isAt, pageOf, SIGN_IN } from "@/lib/pages";
import { useSession } from "@/lib/session";

/** Chuyển trang không tải lại, nên tự đặt tên cửa sổ và đưa tiêu điểm về đầu nội dung như khi mở một trang mới. */
function useArrival() {
  const path = useLocation({ select: (l) => l.pathname });
  const last = useRef(path);
  useEffect(() => {
    const page = isAt(SIGN_IN.href, path) ? SIGN_IN : pageOf(path);
    document.title = page ? `${page.name} · ROP` : "ROP";
    if (last.current !== path) document.getElementById("main")?.focus({ preventScroll: true });
    last.current = path;
  }, [path]);
  return path;
}

const TopBar = ({ children }: { children: React.ReactNode }) => (
  <header data-slot="topbar" className="topbar sticky top-0 z-20 flex h-16 shrink-0 items-center gap-3 bg-background px-4 sm:px-6 md:rounded-t-xl">{children}</header>
);

function Content({ children }: { children: React.ReactNode }) {
  return (
    <>
      <main id="main" tabIndex={-1} className="@container/content mx-auto w-full max-w-[84rem] flex-1 px-4 pt-4 pb-8 outline-none sm:px-6">
        <LazyMotion features={domAnimation} strict><MotionConfig reducedMotion="user">{children}</MotionConfig></LazyMotion>
      </main>
      <footer className="mx-auto w-full max-w-[84rem] px-4 pb-5 sm:px-6"><p className="note max-w-none">Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán.</p></footer>
    </>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = useArrival();
  const skip = <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-card focus:px-4 focus:py-2 focus:text-card-foreground">Tới nội dung</a>;
  if (!me) return (
    <div className="flex min-h-svh flex-col bg-background">
      {skip}
      <TopBar>{!isAt(SIGN_IN.href, path) && <Link href="/" className="inline-flex min-h-11 items-center gap-2.5 font-semibold"><span aria-hidden="true" className="grid size-8 place-items-center rounded-lg bg-primary text-primary-foreground"><Eye className="size-4" /></span>ROP</Link>}<div className="ml-auto"><ThemeSwitch /></div></TopBar>
      <Content>{children}</Content>
    </div>
  );
  return (
    <SidebarProvider>
      {skip}
      <AppSidebar me={me} />
      <SidebarInset>
        <TopBar>
          <SidebarTrigger />
          <span aria-hidden="true" className="h-6 w-px bg-border max-sm:hidden" />
          <QuickSearch me={me} signOut={signOut} />
          <div className="ml-auto flex items-center gap-1 sm:gap-2"><ThemeSwitch /><Account me={me} signOut={signOut} /></div>
        </TopBar>
        <Content>{children}</Content>
      </SidebarInset>
    </SidebarProvider>
  );
}
