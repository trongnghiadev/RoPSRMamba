"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Problem } from "@/components/Gate";
import { ApiError, devUsers, type DevUser } from "@/lib/api";
import { allowed, PAGES } from "@/lib/pages";
import { useSession } from "@/lib/session";

const ROLES: Record<string, string> = { doctor: "bác sĩ", technician: "kỹ thuật viên", org_admin: "quản trị đơn vị", sys_admin: "quản trị hệ thống" };

export default function Home() {
  const { me, ready, error } = useSession();
  if (!ready) return <p className="muted">Đang tải…</p>;
  if (!me) return <SignIn before={error} />;
  const open = PAGES.filter((p) => allowed(p.needs, me.permissions));
  return (
    <>
      <h1>Xin chào {me.id}</h1>
      {open.length === 0 && <p>Tài khoản này chưa có trang nào dùng được. Đăng xuất rồi chọn tài khoản khác.</p>}
      <ul className="pages">
        {open.map((p) => <li key={p.href}><Link href={p.href}>{p.name}</Link><p>{p.about}</p></li>)}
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
    <>
      <h1>Chọn người dùng mô phỏng</h1>
      <p>Bản chạy trên máy không có mật khẩu. Mỗi tài khoản thấy những trang khác nhau theo quyền của mình.</p>
      {closed ? <p role="alert" className="problem">API chưa mở đăng nhập giả lập. Chạy API với biến môi trường <code>DEV_LOGIN=1</code>.</p> : error ? <Problem error={error} /> : null}
      {users && (
        <div className="scroll">
          <table>
            <thead><tr><th>Tài khoản</th><th>Vai trò</th><th>Trang dùng được</th><th><span className="sr">Đăng nhập</span></th></tr></thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.id}</td>
                  <td>{u.roles.map((r) => ROLES[r] ?? r).join(", ") || "—"}</td>
                  <td>{PAGES.filter((p) => allowed(p.needs, u.permissions)).map((p) => p.name).join(", ") || "—"}</td>
                  <td><button type="button" disabled={busy !== ""} onClick={() => enter(u.id)} aria-label={`Đăng nhập bằng ${u.id}`}>{busy === u.id ? "Đang vào…" : "Đăng nhập"}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
