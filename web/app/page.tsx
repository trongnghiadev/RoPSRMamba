"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { cn } from "cn";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Problem } from "@/components/Gate";
import { Card, Eye } from "@/components/Glass";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, devUsers, type DevUser } from "@/lib/api";
import { allowed, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

const ROLES: Record<string, string> = { doctor: "bác sĩ", technician: "kỹ thuật viên", org_admin: "quản trị đơn vị", sys_admin: "quản trị hệ thống" };

export default function Home() {
  const { me, ready, error } = useSession();
  if (!ready) return <Loading />;
  if (!me) return <SignIn before={error} />;
  const open = PAGES.filter((p) => allowed(p.needs, me.permissions));
  return (
    <Front title={`Xin chào ${me.id}`} about="Chọn việc bạn muốn làm. Mỗi tài khoản chỉ thấy những trang mình có quyền dùng.">
      {open.length === 0 && <Notice>Tài khoản này chưa có trang nào dùng được. Đăng xuất rồi chọn tài khoản khác.</Notice>}
      <ul className="grid gap-4 sm:grid-cols-2">
        {open.map((p, i) => (
          <li key={p.href} className={cn((i === 0 || (i === open.length - 1 && open.length % 2 === 0)) && "sm:col-span-2")}>
            <Card turn={i} className={cn("relative flex h-full flex-col gap-1", i === 0 && "md:!p-8", "has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-offset-2 has-[a:focus-visible]:outline-ring")}>
              <p.icon aria-hidden="true" className={cn("mb-2 shrink-0 text-link", i === 0 ? "size-8" : "size-6")} />
              <h2 className={i === 0 ? "!text-[1.75rem] !leading-tight !font-medium tracking-tight" : undefined}><Link href={p.href} className="outline-none after:absolute after:inset-0 after:rounded-xl">{p.name}</Link></h2>
              <p className={i === 0 ? undefined : "note"}>{p.about}</p>
            </Card>
          </li>
        ))}
      </ul>
    </Front>
  );
}

/** Bố cục của trang đầu: hình minh họa bên trái, việc cần làm bên phải. Màn hình nhỏ bỏ hình để tới việc cần làm ngay. */
function Front({ title, about, children }: { title: string; about: string; children: React.ReactNode }) {
  return (
    <div className="grid items-start gap-x-10 xl:grid-cols-[36fr_64fr]">
      <div>
        <PageHead title={title} about={about} />
        <div className="hidden flex-col items-center xl:flex"><Eye /><p className="note -mt-4">Hình minh họa</p></div>
      </div>
      <div className="min-w-0 space-y-4 xl:self-center">{children}</div>
    </div>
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
    <Front title="Chọn người dùng mô phỏng" about="Bản chạy trên máy không có mật khẩu. Mỗi tài khoản thấy những trang khác nhau theo quyền của mình.">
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
    </Front>
  );
}
