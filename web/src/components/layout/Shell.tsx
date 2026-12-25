import { useEffect, useRef } from "react";
import { useLocation } from "@tanstack/react-router";
import { domAnimation, LazyMotion, MotionConfig } from "motion/react";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { QuickSearch, ThemeSwitch } from "@/components/layout/Header";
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

function Body({ children }: { children: React.ReactNode }) {
  return (
    <>
      <main id="main" tabIndex={-1} className="@container/content mx-auto w-full max-w-[90rem] flex-1 px-4 py-5 outline-none lg:px-6">
        <LazyMotion features={domAnimation} strict><MotionConfig reducedMotion="user">{children}</MotionConfig></LazyMotion>
      </main>
      <footer className="mx-auto w-full max-w-[90rem] px-4 pt-1 pb-4 lg:px-6"><p className="note max-w-none">Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán.</p></footer>
    </>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  useArrival();
  const skip = <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-card focus:px-4 focus:py-2">Tới nội dung</a>;
  if (!me) return (
    <div className="flex min-h-svh flex-col bg-background">
      {skip}
      <header className="mx-auto flex h-16 w-full max-w-[90rem] items-center justify-between px-4 lg:px-6"><Link href="/" className="inline-flex min-h-11 items-center text-lg font-semibold tracking-tight">ROP</Link><ThemeSwitch /></header>
      <Body>{children}</Body>
    </div>
  );
  return (
    <SidebarProvider>
      {skip}
      <AppSidebar me={me} signOut={signOut} />
      <SidebarInset>
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b bg-background/85 px-4 backdrop-blur-lg md:rounded-t-xl">
          <SidebarTrigger />
          <div aria-hidden="true" className="h-6 w-px bg-border" />
          <QuickSearch me={me} signOut={signOut} />
          <div className="ml-auto"><ThemeSwitch /></div>
        </header>
        <Body>{children}</Body>
      </SidebarInset>
    </SidebarProvider>
  );
}
