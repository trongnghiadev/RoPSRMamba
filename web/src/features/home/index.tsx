import { useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Problem } from "@/components/Gate";
import { Card, Chip, Grid } from "@/components/Card";
import { Button } from "@/components/ui/button";
import { roleNames } from "@/lib/admin";
import { initials } from "@/lib/format";
import { ApiError, devUsers, type DevUser } from "@/lib/api";
import { allowed, groups, PAGES } from "@/lib/pages";
import { type Me, useSession } from "@/lib/session";
import { Glance } from "./Glance";
import { Panels } from "./Panels";

export default function Home() {
  const { me, ready, error } = useSession();
  if (!ready) return <Loading />;
  if (!me) return <SignIn before={error} />;
  const open = groups(me.permissions).flatMap((g) => g.pages);
  return (
    <>
      <PageHead title={`Xin chào ${me.id}`} about="Tình hình lúc mở trang này. Bấm một thẻ để vào việc đó." />
      {open.length === 0 && <Notice>Tài khoản này chưa có trang nào dùng được. Đăng xuất rồi chọn tài khoản khác.</Notice>}
      <Grid role="list" className={open.length === 5 || open.length === 6 ? "@min-[54rem]/content:grid-cols-3" : undefined}>
        {open.map((p) => <div role="listitem" key={p.href}><Glance page={p} org={me.org_id} /></div>)}
      </Grid>
      <Panels me={me} />
    </>
  );
}

function SignIn({ before }: { before: unknown }) {
  const { signIn } = useSession();
  const [users, setUsers] = useState<DevUser[] | null>(null);
  const [error, setError] = useState<unknown>(before);
  const [busy, setBusy] = useState("");
  useEffect(() => {
    devUsers().then(setUsers).catch(setError);
  }, []);
  const closed = error instanceof ApiError && error.status === 404 && !users;
  const enter = async (id: string) => {
    setBusy(id);
    setError(null);
    await signIn(id).catch(setError);
    setBusy("");
  };
  return (
    <div className="mx-auto max-w-2xl @2xl/content:pt-8">
      <PageHead title="Chọn người dùng mô phỏng" about="Bản chạy trên máy không có mật khẩu. Mỗi tài khoản thấy những trang khác nhau theo quyền của mình." />
      {closed ? <Notice kind="error">API chưa mở đăng nhập giả lập. Chạy API với biến môi trường <code>DEV_LOGIN=1</code>.</Notice> : error ? <div className="mb-4"><Problem error={error} /></div> : null}
      {!users && !error && <Loading className="h-96" />}
      {users?.length === 0 && <Notice>Database chưa có người dùng nào. Nạp dữ liệu mẫu rồi tải lại trang.</Notice>}
      {users && users.length > 0 && (
        <Card className="!p-0">
          <ul aria-label="Tài khoản mô phỏng" className="divide-y">{users.map((u) => {
            const open = PAGES.filter((p) => allowed(p.needs, u.permissions));
            return (
              <li key={u.id} className="flex items-center gap-4 p-4 sm:px-6">
                <Chip className="size-10 rounded-full text-sm font-medium uppercase">{initials(u.id)}</Chip>
                <div className="min-w-0 flex-1">
                  <p className="font-medium [overflow-wrap:anywhere]">{u.id}</p>
                  <p className="text-sm first-letter:uppercase">{roleNames(u.roles) || "chưa có vai trò"}</p>
                  <p className="note mt-1">{open.map((p) => p.name).join(", ") || "Chưa có trang nào"}</p>
                </div>
                <Button variant="outline" size="sm" disabled={busy !== ""} onClick={() => enter(u.id)} aria-label={`Đăng nhập bằng ${u.id}`}>{busy === u.id ? "Đang vào…" : "Đăng nhập"}<ChevronRight aria-hidden="true" /></Button>
              </li>
            );
          })}</ul>
        </Card>
      )}
    </div>
  );
}
