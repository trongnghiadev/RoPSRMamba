import { useEffect, useState } from "react";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Problem } from "@/components/Gate";
import { Card, Chip } from "@/components/Glass";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { initials } from "@/lib/format";
import { ApiError, devUsers, type DevUser } from "@/lib/api";
import { allowed, groups, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";
import { Glance } from "./Glance";

const ROLES: Record<string, string> = { doctor: "bác sĩ", technician: "kỹ thuật viên", org_admin: "quản trị đơn vị", sys_admin: "quản trị hệ thống" };

export default function Home() {
  const { me, ready, error } = useSession();
  if (!ready) return <Loading />;
  if (!me) return <SignIn before={error} />;
  const open = groups(me.permissions);
  return (
    <>
      <PageHead title={`Xin chào ${me.id}`} about="Tình hình lúc mở trang này. Bấm một thẻ để vào việc đó." />
      {open.length === 0 && <Notice>Tài khoản này chưa có trang nào dùng được. Đăng xuất rồi chọn tài khoản khác.</Notice>}
      <ul className="flex flex-wrap gap-4 *:min-w-0 *:flex-[1_1_19rem]">
        {open.flatMap((g) => g.pages).map((p, i) => (
          <li key={p.href}>
            <Card turn={i} className="relative flex h-full flex-col gap-4 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-offset-2 has-[a:focus-visible]:outline-ring">
              <div className="flex items-center gap-3">
                <Chip><p.icon /></Chip>
                <h2><Link href={p.href} className="outline-none after:absolute after:inset-0 after:rounded-xl">{p.name}</Link></h2>
              </div>
              <Glance href={p.href} org={me.org_id} about={p.about} />
            </Card>
          </li>
        ))}
      </ul>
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
    <div className="mx-auto max-w-4xl @2xl/content:pt-6">
      <PageHead title="Chọn người dùng mô phỏng" about="Bản chạy trên máy không có mật khẩu. Mỗi tài khoản thấy những trang khác nhau theo quyền của mình." />
      <Card flat>
        {closed ? <Notice kind="error">API chưa mở đăng nhập giả lập. Chạy API với biến môi trường <code>DEV_LOGIN=1</code>.</Notice> : error ? <Problem error={error} /> : null}
        {!users && !error && <Loading className="h-72" />}
        {users?.length === 0 && <Notice>Database chưa có người dùng nào. Nạp dữ liệu mẫu rồi tải lại trang.</Notice>}
        {users && users.length > 0 && (
          <Table label="Tài khoản mô phỏng">
            <TableHeader><tr><TableHead>Tài khoản</TableHead><TableHead>Vai trò</TableHead><TableHead>Trang dùng được</TableHead><TableHead><span className="sr-only">Đăng nhập</span></TableHead></tr></TableHeader>
            <TableBody>
              {users.map((u) => (
                <TableRow key={u.id}>
                  <TableCell className="font-medium"><span className="flex items-center gap-3"><Chip className="size-10 text-xs font-semibold uppercase">{initials(u.id)}</Chip>{u.id}</span></TableCell>
                  <TableCell>{u.roles.map((r) => ROLES[r] ?? r).join(", ") || "—"}</TableCell>
                  <TableCell>{PAGES.filter((p) => allowed(p.needs, u.permissions)).map((p) => p.name).join(", ") || "—"}</TableCell>
                  <TableCell className="text-right"><Button size="sm" disabled={busy !== ""} onClick={() => enter(u.id)} aria-label={`Đăng nhập bằng ${u.id}`}>{busy === u.id ? "Đang vào…" : "Đăng nhập"}</Button></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
