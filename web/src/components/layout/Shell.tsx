import { useEffect, useRef } from "react";
import { useLocation } from "@tanstack/react-router";
import { domAnimation, LazyMotion, MotionConfig } from "motion/react";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { Account, QuickSearch, ThemeSwitch } from "@/components/layout/Header";
import { Link } from "@/components/Link";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { IMAGE_PAGE, isAt, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

/** Chuyển trang không tải lại, nên tự đặt tên cửa sổ và đưa tiêu điểm về đầu nội dung như khi mở một trang mới. */
function useArrival() {
  const path = useLocation({ select: (l) => l.pathname });
  const last = useRef(path);
  useEffect(() => {
    const page = [...PAGES, IMAGE_PAGE].find((p) => isAt(p.href, path));
    document.title = page ? `${page.name} · ROP` : "ROP";
    if (last.current !== path) document.getElementById("main")?.focus({ preventScroll: true });
    last.current = path;
  }, [path]);
}

/** Thanh đầu trang nổi. Dải bao quanh vẽ lại đúng phần biển sâu phía sau, nên nội dung cuộn lên thì khuất sau dải chứ không lòi ra ở mép. */
const TopBar = ({ children }: { children: React.ReactNode }) => (
  <div data-slot="topbar" className="deep sticky top-0 z-20 -mx-3 px-3 pt-3 pb-3 md:pt-4 md:pb-4">
    <header className="float float-bar flex h-16 items-center gap-2 rounded-full px-2.5 sm:gap-3 sm:px-3">{children}</header>
  </div>
);

function Stage({ children }: { children: React.ReactNode }) {
  return (
    <div className="stage flex flex-1 flex-col">
      <main id="main" tabIndex={-1} className="@container/content mx-auto w-full max-w-[96rem] flex-1 px-4 pt-6 pb-5 outline-none sm:px-6 lg:px-8 lg:pt-8">
        <LazyMotion features={domAnimation} strict><MotionConfig reducedMotion="user">{children}</MotionConfig></LazyMotion>
      </main>
      <footer className="mx-auto w-full max-w-[96rem] px-4 pt-1 pb-5 sm:px-6 lg:px-8"><p className="note max-w-none">Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán.</p></footer>
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  useArrival();
  const skip = <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-full focus:bg-card focus:px-4 focus:py-2 focus:text-card-foreground">Tới nội dung</a>;
  if (!me) return (
    <div className="deep flex min-h-svh flex-col px-3 pb-3 md:px-4 md:pb-4">
      {skip}
      <TopBar><Link href="/" className="inline-flex min-h-11 items-center rounded-full px-3 text-lg font-semibold tracking-tight">ROP</Link><div className="ml-auto"><ThemeSwitch /></div></TopBar>
      <Stage>{children}</Stage>
    </div>
  );
  return (
    <SidebarProvider>
      {skip}
      <AppSidebar me={me} />
      <SidebarInset>
        <TopBar>
          <SidebarTrigger />
          <QuickSearch me={me} signOut={signOut} />
          <div className="ml-auto flex items-center gap-2"><ThemeSwitch /><Account me={me} signOut={signOut} /></div>
        </TopBar>
        <Stage>{children}</Stage>
      </SidebarInset>
    </SidebarProvider>
  );
}
