"use client";
import Link from "next/link";
import { message } from "@/lib/api";
import { allowed, IMAGE_PAGE, PAGES } from "@/lib/pages";
import { type Me, useSession } from "@/lib/session";

/** Chỉ để giao diện nói rõ lý do; API mới là nơi chặn quyền. */
export function Gate({ href, children }: { href: string; children: (me: Me) => React.ReactNode }) {
  const { me, ready, error } = useSession();
  const page = [...PAGES, IMAGE_PAGE].find((p) => p.href === href)!;
  if (!ready) return <p className="muted">Đang tải…</p>;
  if (!me) return (
    <>
      <h1>{page.name}</h1>
      {error ? <Problem error={error} /> : <p>Bạn cần đăng nhập để xem trang này.</p>}
      <p><Link href="/">Tới trang đăng nhập</Link></p>
    </>
  );
  if (!allowed(page.needs, me.permissions)) return (
    <>
      <h1>{page.name}</h1>
      <p>Tài khoản {me.id} không có quyền xem trang này. Trang dành cho {page.who}.</p>
    </>
  );
  return <>{children(me)}</>;
}

export function Problem({ error }: { error: unknown }) {
  return <p role="alert" className="problem"><span aria-hidden="true">⚠</span> {message(error)}</p>;
}
