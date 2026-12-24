"use client";
import Link from "next/link";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Button } from "@/components/ui/button";
import { ApiError, message } from "@/lib/api";
import { allowed, IMAGE_PAGE, PAGES } from "@/lib/pages";
import { type Me, useSession } from "@/lib/session";

/** Chỉ để giao diện nói rõ lý do; API mới là nơi chặn quyền. */
export function Gate({ href, children }: { href: string; children: (me: Me) => React.ReactNode }) {
  const { me, ready, error } = useSession();
  const page = [...PAGES, IMAGE_PAGE].find((p) => p.href === href)!;
  if (!ready) return <><PageHead title={page.name} /><Loading /></>;
  if (!me) return (
    <>
      <PageHead title={page.name} />
      {error ? <Problem error={error} /> : <Notice>Bạn cần đăng nhập để xem trang này.</Notice>}
      <Button asChild className="mt-4"><Link href="/">Tới trang đăng nhập</Link></Button>
    </>
  );
  if (!allowed(page.needs, me.permissions)) return (
    <>
      <PageHead title={page.name} />
      <Notice>Tài khoản {me.id} không có quyền xem trang này. Trang dành cho {page.who}.</Notice>
    </>
  );
  return <>{children(me)}</>;
}

export function Problem({ error }: { error: unknown }) {
  const { me, signOut } = useSession();
  const expired = me && error instanceof ApiError && error.status === 401;
  return (
    <Notice kind="error">
      {message(error)}
      {expired && <> <Link href="/" className="link" onClick={signOut}>Tới trang đăng nhập</Link></>}
    </Notice>
  );
}
