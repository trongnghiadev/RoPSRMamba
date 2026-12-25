import { useEffect, useState } from "react";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Problem } from "@/components/Gate";
import { Card } from "@/components/Glass";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, devUsers, type DevUser } from "@/lib/api";
import { allowed, groups, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

const ROLES: Record<string, string> = { doctor: "bác sĩ", technician: "kỹ thuật viên", org_admin: "quản trị đơn vị", sys_admin: "quản trị hệ thống" };

export default function Home() {
  const { me, ready, error } = useSession();
  if (!ready) return <Loading />;
  if (!me) return <SignIn before={error} />;
  const open = groups(me.permissions);
  return (
    <>
      <PageHead title={`Xin chào ${me.id}`} about="Chọn việc bạn muốn làm. Mỗi tài khoản chỉ thấy những trang mình có quyền dùng." />
      {open.length === 0 && <Notice>Tài khoản này chưa có trang nào dùng được. Đăng xuất rồi chọn tài khoản khác.</Notice>}
      <div className="space-y-6">
        {open.map((g, i) => (
          <section key={g.name} aria-labelledby={`nhom-${i}`}>
            <h2 id={`nhom-${i}`} className="mb-3 !text-base">{g.name}</h2>
            <ul className="grid gap-4 @xl/content:grid-cols-2">
              {g.pages.map((p, j) => (
                <li key={p.href}>
                  <Card turn={i + j} className="relative flex h-full items-start gap-4 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-offset-2 has-[a:focus-visible]:outline-ring">
                    <span aria-hidden="true" className="grid size-10 shrink-0 place-items-center rounded-lg bg-secondary text-secondary-foreground"><p.icon className="size-5" /></span>
                    <div className="min-w-0">
                      <h3><Link href={p.href} className="outline-none after:absolute after:inset-0 after:rounded-xl">{p.name}</Link></h3>
                      <p className="note mt-1">{p.about}</p>
                    </div>
                  </Card>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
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
    <div className="mx-auto max-w-4xl @2xl/content:pt-8">
      <Card flat>
        <PageHead title="Chọn người dùng mô phỏng" about="Bản chạy trên máy không có mật khẩu. Mỗi tài khoản thấy những trang khác nhau theo quyền của mình." />
        {closed ? <Notice kind="error">API chưa mở đăng nhập giả lập. Chạy API với biến môi trường <code>DEV_LOGIN=1</code>.</Notice> : error ? <Problem error={error} /> : null}
        {!users && !error && <Loading className="h-72" />}
        {users?.length === 0 && <Notice>Database chưa có người dùng nào. Nạp dữ liệu mẫu rồi tải lại trang.</Notice>}
        {users && users.length > 0 && (
          <Table label="Tài khoản mô phỏng">
            <TableHeader><tr><TableHead>Tài khoản</TableHead><TableHead>Vai trò</TableHead><TableHead>Trang dùng được</TableHead><TableHead><span className="sr-only">Đăng nhập</span></TableHead></tr></TableHeader>
            <TableBody>
              {users.map((u) => (
                <TableRow key={u.id}>
                  <TableCell className="font-medium">{u.id}</TableCell>
                  <TableCell>{u.roles.map((r) => ROLES[r] ?? r).join(", ") || "—"}</TableCell>
                  <TableCell>{PAGES.filter((p) => allowed(p.needs, u.permissions)).map((p) => p.name).join(", ") || "—"}</TableCell>
                  <TableCell className="text-right"><Button variant="secondary" size="sm" disabled={busy !== ""} onClick={() => enter(u.id)} aria-label={`Đăng nhập bằng ${u.id}`}>{busy === u.id ? "Đang vào…" : "Đăng nhập"}</Button></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
