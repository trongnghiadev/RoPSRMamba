"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { allowed, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = usePathname();
  return (
    <>
      <a className="skip" href="#main">Tới nội dung</a>
      <header className="top">
        <Link href="/" className="brand">ROP</Link>
        {me && (
          <nav aria-label="Các trang">
            {PAGES.filter((p) => allowed(p.needs, me.permissions)).map((p) => (
              <Link key={p.href} href={p.href} aria-current={path.startsWith(p.href.slice(0, -1)) ? "page" : undefined}>{p.name}</Link>
            ))}
          </nav>
        )}
        {me && (
          <div className="who">
            <span title={me.org_id ?? undefined}>{me.id}</span>
            <button type="button" className="quiet" onClick={signOut}>Đăng xuất</button>
          </div>
        )}
      </header>
      <main id="main">{children}</main>
      <footer>Dữ liệu công khai đã khử định danh, người dùng mô phỏng. Không dùng để chẩn đoán.</footer>
    </>
  );
}
