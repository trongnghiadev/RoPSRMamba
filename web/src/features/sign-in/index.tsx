import { useCallback, useEffect, useRef, useState } from "react";
import { useSearch } from "@tanstack/react-router";
import { Building2, Eye, LoaderCircle, LogIn, Microscope, Pause, Play, Server, Stethoscope, type LucideIcon } from "lucide-react";
import { Card, TONES } from "@/components/Card";
import { Loading, Notice } from "@/components/Common";
import { Problem } from "@/components/Gate";
import { Go } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { nameOf, ROLES, roleNames } from "@/lib/admin";
import { ApiError, devUsers, loadSession, message, type DevUser } from "@/lib/api";
import { groups, landing, pageOf } from "@/lib/pages";
import { useSession } from "@/lib/session";

const ICONS: Record<string, LucideIcon> = { doctor: Stethoscope, technician: Microscope, org_admin: Building2, sys_admin: Server };

/** Đang gửi thì nút chỉ mờ đi, không `disabled`, để người dùng bàn phím không mất chỗ. */
const WAIT = "aria-disabled:cursor-default aria-disabled:opacity-60";

/** Vai trò rộng nhất của một tài khoản: quản trị đơn vị thường cũng là bác sĩ. */
const mainRole = (u: DevUser) => Object.keys(ROLES).findLast((r) => u.roles.includes(r));

export default function SignInPage() {
  const { me, ready, error } = useSession();
  const { redirect } = useSearch({ strict: false }) as { redirect?: string };
  if (!ready) return <Loading className="mx-auto h-96 max-w-4xl" />;
  if (me) return <Go href={landing(redirect, me.permissions)} />;
  return <SignIn before={error} wanted={redirect} />;
}

function SignIn({ before, wanted }: { before: unknown; wanted?: string }) {
  const { signIn } = useSession();
  const [users, setUsers] = useState<DevUser[] | null>(null);
  const [error, setError] = useState<unknown>(before);          // vì sao phải đăng nhập lại, hoặc lần đăng nhập vừa hỏng
  const [listError, setListError] = useState<unknown>(null);
  const [id, setId] = useState("");
  const [empty, setEmpty] = useState(false);
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLSelectElement>(null);
  const read = useCallback(() => { setListError(null); devUsers().then(setUsers).catch(setListError); }, []);
  useEffect(read, [read]);

  const enter = async (who: string) => {
    if (busy) return;
    if (!who) { setEmpty(true); field.current?.focus(); return; }
    setId(who);
    setEmpty(false);
    setBusy(true);
    setError(null);
    await signIn(who).catch(setError);
    setBusy(false);
  };
  const closed = listError instanceof ApiError && listError.status === 404;
  // phiên cũ còn giữ vì lúc mở web không gọi được API: tải lại trang thì vào tiếp được, không phải chọn lại
  const again = () => { if (loadSession()) location.reload(); else read(); };
  const chosen = users?.find((u) => u.id === id);
  const names = Object.fromEntries((users ?? []).map((u) => [u.id, u.name]));
  const next = wanted ? pageOf(wanted.split("?")[0]) : undefined;
  const refused = next && chosen && landing(wanted, chosen.permissions) === "/";
  const quick = Object.keys(ROLES).flatMap((role) => { const u = users?.find((x) => mainRole(x) === role); return u ? [{ role, id: u.id, name: u.name }] : []; });
  return (
    <div className="mx-auto max-w-4xl @2xl/content:pt-6">
      <p className="mb-6 flex items-center justify-center gap-2.5 text-xl font-medium"><span aria-hidden="true" className="grid size-9 place-items-center rounded-lg bg-primary text-primary-foreground"><Eye className="size-5" /></span>ROP</p>
      <Card className="grid overflow-hidden !p-0 @3xl/content:min-h-[33rem] @3xl/content:grid-cols-2">
        <div className="min-w-0 p-6 @3xl/content:p-8">
          <h1 className="text-lg">Đăng nhập</h1>
          <p className="note mt-1">Bản chạy trên máy chỉ có tài khoản mô phỏng, không có mật khẩu.</p>
          <div className="mt-6 grid gap-4">
            {error ? <Problem error={error} /> : null}
            {closed ? <Notice kind="error">API chưa mở đăng nhập giả lập. Chạy API với biến môi trường <code>DEV_LOGIN=1</code>.</Notice> : listError && !(error && message(error) === message(listError)) ? <Problem error={listError} /> : null}
            {!users && !listError && <Loading className="h-72" />}
            {listError ? <Button variant="outline" onClick={again}>Thử lại</Button> : null}
            {users?.length === 0 && <Notice>Database chưa có người dùng nào. Nạp dữ liệu mẫu rồi tải lại trang.</Notice>}
          </div>
          {users && users.length > 0 && (
            <>
              <form className="mt-2 grid gap-4" noValidate onSubmit={(e) => { e.preventDefault(); enter(id); }}>
                <div className="grid gap-2 *:data-[slot=native-select-wrapper]:w-full">
                  <label htmlFor="account" className="text-sm font-medium">Tài khoản</label>
                  <NativeSelect ref={field} id="account" value={id} aria-invalid={empty} aria-describedby={empty ? "account-error" : undefined} onChange={(e) => { setId(e.target.value); setEmpty(false); }}>
                    <option value="" disabled>Chọn một tài khoản</option>
                    {[...new Set(users.map((u) => u.org_id))].map((org) => (
                      <optgroup key={org ?? ""} label={org ?? "Toàn hệ thống"}>
                        {users.filter((u) => u.org_id === org).map((u) => <option key={u.id} value={u.id}>{nameOf(names, u.id)}, {roleNames(u.roles) || "chưa có vai trò"}</option>)}
                      </optgroup>
                    ))}
                  </NativeSelect>
                  {empty && <p id="account-error" role="alert" className="text-sm text-error">Chọn một tài khoản trước khi đăng nhập.</p>}
                </div>
                <Button type="submit" aria-disabled={busy} className={WAIT}>{busy ? <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin" /> : <LogIn aria-hidden="true" />}{busy ? "Đang vào…" : "Đăng nhập"}</Button>
                {next && <p className="note">{refused ? `Tài khoản này không mở được trang ${next.name}, nên sẽ vào trang chính.` : `Đăng nhập xong sẽ mở trang ${next.name}.`}</p>}
              </form>
              {quick.length > 0 && (
                <>
                  <p className="my-6 flex items-center gap-3 text-sm text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">hoặc vào ngay với vai trò</p>
                  <ul aria-label="Vào ngay với vai trò" className="grid gap-2 @md/content:grid-cols-2">
                    {quick.map(({ role, id: who, name }) => {
                      const Icon = ICONS[role];
                      return (
                        <li key={role}>
                          <Button variant="outline" aria-disabled={busy} onClick={() => enter(who)} className={`${WAIT} h-auto w-full justify-start gap-3 py-2.5 text-left`}>
                            <Icon aria-hidden="true" /><span className="min-w-0"><span className="block first-letter:uppercase">{ROLES[role]}</span><span className="block truncate font-normal text-muted-foreground">{name}</span></span>
                          </Button>
                        </li>
                      );
                    })}
                  </ul>
                </>
              )}
            </>
          )}
        </div>
        <section aria-labelledby="opens" className={`${TONES.people} flex min-w-0 flex-col rounded-none p-6 @3xl/content:p-8`}>
          <h2 id="opens" className="text-lg">{chosen ? "Tài khoản này mở được" : "Mỗi tài khoản thấy một phần khác nhau"}</h2>
          {chosen ? <Opens user={chosen} /> : (
            <>
              <p className="mt-2 max-w-[36ch] text-sm text-muted-foreground">Chọn một tài khoản để xem trước những trang nó mở được. Bác sĩ thấy bệnh nhân của đơn vị mình, quản trị hệ thống thấy hạ tầng nhưng không thấy bệnh nhân.</p>
              <Scan />
            </>
          )}
        </section>
      </Card>
    </div>
  );
}

const CALM = "(prefers-reduced-motion: reduce)";

/** Ảnh động mô phỏng các bước nhận diện, vẽ bằng `tools/draw_scan.py`. Máy đặt giảm chuyển động thì đứng yên ở bước kết quả cho tới khi bấm chạy. */
function Scan() {
  const [play, setPlay] = useState(() => !window.matchMedia?.(CALM).matches);
  useEffect(() => {
    const calm = window.matchMedia?.(CALM), follow = () => setPlay(!calm.matches);
    calm?.addEventListener("change", follow);
    return () => calm?.removeEventListener("change", follow);
  }, []);
  return (
    <figure className="m-auto flex flex-col items-center pt-6 @max-3xl/content:hidden">
      <img src={play ? "/scan.webp" : "/scan-still.webp"} width={448} height={512} loading="lazy" className="h-auto w-72 max-w-full" alt={play ? "Mô phỏng các bước nhận diện ROP: chụp đáy mắt, cắt vùng võng mạc, tăng tương phản, mô hình chấm điểm, ra dự đoán, rồi tô vùng mô hình chú ý như khi người dùng bấm xem." : "Mô phỏng nhận diện ROP, dừng ở bước kết quả: dự đoán có ROP."} />
      <figcaption className="note max-w-[40ch] text-center">Mô phỏng bằng hình vẽ, không phải ảnh bệnh nhân. Kết quả và vùng chú ý là dựng sẵn.</figcaption>
      <Button variant="ghost" size="sm" className="mt-2" onClick={() => setPlay(!play)}>{play ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}{play ? "Dừng" : "Chạy mô phỏng"}</Button>
    </figure>
  );
}

function Opens({ user }: { user: DevUser }) {
  const open = groups(user.permissions);
  if (open.length === 0) return <p className="mt-2 text-sm text-muted-foreground">Chưa có trang nào.</p>;
  return (
    <div className="mt-5 grid gap-5">
      {open.map((g) => (
        <div key={g.name}>
          <h3 className="text-sm font-normal text-muted-foreground">{g.name}</h3>
          <ul className="mt-2 grid gap-2">{g.pages.map((p) => <li key={p.href} className="flex items-center gap-3 text-sm font-medium"><p.icon aria-hidden="true" className="size-4 shrink-0" />{p.name}</li>)}</ul>
        </div>
      ))}
    </div>
  );
}
