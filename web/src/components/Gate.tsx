import { useLocation } from "@tanstack/react-router";
import { Go, Link } from "@/components/Link";
import { Loading, Notice, PageHead } from "@/components/Common";
import { ApiError, message } from "@/lib/api";
import { allowed, IMAGE_PAGE, PAGES, SIGN_IN, signInFrom } from "@/lib/pages";
import { type Me, useSession } from "@/lib/session";

/** Chỉ để giao diện nói rõ lý do; API mới là nơi chặn quyền. */
export function Gate({ href, children }: { href: string; children: (me: Me) => React.ReactNode }) {
  const { me, ready, left } = useSession();
  const here = useLocation({ select: (l) => l.pathname + l.searchStr });
  const page = [...PAGES, IMAGE_PAGE].find((p) => p.href === href)!;
  if (!ready) return <><PageHead title={page.name} /><Loading /></>;
  if (!me) return <Go href={left ? SIGN_IN.href : signInFrom(here)} />;
  if (!allowed(page.needs, me.permissions)) return (
    <>
      <PageHead title={page.name} />
      <Notice>Tài khoản {me.name} không có quyền xem trang này. Trang dành cho {page.who}.</Notice>
    </>
  );
  return <>{children(me)}</>;
}

export function Problem({ error }: { error: unknown }) {
  const { me, expire } = useSession();
  const here = useLocation({ select: (l) => l.pathname + l.searchStr });
  const expired = me && error instanceof ApiError && error.status === 401;
  return (
    <Notice kind="error">
      {message(error)}
      {expired && <> <Link href={signInFrom(here)} replace className="link" onClick={() => expire(error)}>Tới trang đăng nhập</Link></>}
    </Notice>
  );
}
