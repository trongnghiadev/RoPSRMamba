import { useState } from "react";
import { useSearch } from "@tanstack/react-router";
import { Check, Hourglass, Lock, LockOpen, Minus, ShieldCheck, UsersRound } from "lucide-react";
import { Notice, Origin, Status } from "@/components/Common";
import { Confirm } from "@/components/Confirm";
import { byName, type Column, DataTable } from "@/components/DataTable";
import { Card, CardHead, Grid, Stat } from "@/components/Card";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { between, type Permission, type Rights, rightsOf, roleNames, ROLES, type User, USER_STATES, type UsersData, withId } from "@/lib/admin";
import { send } from "@/lib/api";
import { int, moment, plain } from "@/lib/format";
import type { Me } from "@/lib/session";
import { Board } from "./Board";
import { Diff } from "./Rights";

const HREF = "/admin/users/";
export const userHref = (id: string) => `${HREF}?id=${encodeURIComponent(id)}`;
const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

export default function Users() {
  const { id } = useSearch({ strict: false }) as { id?: string };
  return (
    <Board<UsersData> href={HREF} path="/admin/users" title={(d) => d?.users.find((u) => u.id === id)?.display_name ?? id} about={id ? "Vai trò, quyền riêng và trạng thái của tài khoản này." : undefined} back={id && <Link href={HREF} className="link">Tài khoản và quyền</Link>}>
      {(d, reload, me) => {
        if (!id) return <List d={d} me={me} />;
        const u = d.users.find((x) => x.id === id);
        return u ? <Editor key={id} d={d} u={u} me={me} reload={reload} /> : <Notice>Không có tài khoản này, hoặc tài khoản thuộc đơn vị khác.</Notice>;
      }}
    </Board>
  );
}

const label = (u: User) => withId(u.display_name ? { [u.id]: u.display_name } : {}, u.id);

const COLUMNS: Column<User>[] = [
  { id: "id", header: "Tài khoản", accessorFn: (u) => u.display_name ?? u.id, sortingFn: byName, meta: { className: "min-w-44" }, cell: ({ row: { original: u } }) => <><Link href={userHref(u.id)} className="link font-medium [overflow-wrap:anywhere]">{u.display_name ?? u.id}</Link><span className="note block">{u.display_name && u.id}{u.simulated && <>{u.display_name && ", "}<Origin of="simulated" /></>}</span></> },
  { id: "org", header: "Đơn vị", accessorFn: (u) => u.org_id ?? undefined, cell: ({ getValue }) => getValue() ?? "Toàn hệ thống" },
  { id: "roles", header: "Vai trò", accessorFn: (u) => roleNames(u.roles), meta: { className: "min-w-28" } },
  { id: "count", header: "Quyền", accessorFn: (u) => u.effective.length, cell: ({ row: { original: u } }) => { const own = [u.grant.length && `cấp thêm ${u.grant.length}`, u.deny.length && `chặn ${u.deny.length}`].filter(Boolean).join(", "); return <><span className="num">{int(u.effective.length)}</span>{own && <span className="note block">{own}</span>}</>; } },
  { id: "totp", header: "Hai lớp", accessorFn: (u) => (u.totp_enrolled === null ? "không ghi" : u.totp_enrolled ? "Đã bật" : "Chưa bật"), meta: { className: "whitespace-nowrap" } },
  { id: "status", header: "Trạng thái", accessorFn: (u) => USER_STATES[u.status].text, cell: ({ row: { original: u } }) => <Status kind={USER_STATES[u.status].kind}>{USER_STATES[u.status].text}</Status>, meta: { className: "whitespace-nowrap" } },
];

function List({ d, me }: { d: UsersData; me: Me }) {
  const [text, setText] = useState("");
  const [org, setOrg] = useState("");
  const [status, setStatus] = useState("");
  const fake = (of: (u: User) => boolean) => d.users.some((u) => of(u) && u.simulated) && <Origin of="simulated" />;
  const count = (s: User["status"]) => d.users.filter((u) => u.status === s).length;
  const rows = d.users.filter((u) => (!org || (org === "none" ? u.org_id === null : u.org_id === org)) && (!status || u.status === status) && plain(`${u.id} ${u.display_name ?? ""} ${roleNames(u.roles)}`).includes(plain(text.trim())));
  return (
    <>
      <Grid>
        <Stat tone="people" name="Đang dùng" icon={UsersRound} mark={fake((u) => u.status === "active")} value={int(count("active"))} unit={`trên ${int(d.users.length)} tài khoản`} />
        <Stat tone="people" name="Đã khóa" icon={Lock} mark={fake((u) => u.status === "disabled")} value={int(count("disabled"))} unit="không đăng nhập được" />
        <Stat tone="flow" name="Chưa kích hoạt" icon={Hourglass} mark={fake((u) => u.status === "invited")} value={int(count("invited"))} unit="đã mời nhưng chưa dùng được" />
        <Stat tone="people" name="Đã bật hai lớp" icon={ShieldCheck} mark={fake((u) => !!u.totp_enrolled)} value={int(d.users.filter((u) => u.totp_enrolled).length)} unit={`${int(d.users.filter((u) => u.totp_enrolled === null).length)} tài khoản không ghi`} />
      </Grid>
      <section aria-labelledby="accounts" className="space-y-4">
        <div className="flex flex-wrap gap-3">
          <Input type="search" aria-label="Tìm tài khoản" placeholder="Tìm theo tên hoặc vai trò" value={text} onChange={(e) => setText(e.target.value)} className="sm:max-w-72" />
          {d.orgs.length > 1 && <NativeSelect aria-label="Đơn vị" value={org} onChange={(e) => setOrg(e.target.value)}><option value="">Mọi đơn vị</option><option value="none">Toàn hệ thống</option>{d.orgs.map((o) => <option key={o.id}>{o.id}</option>)}</NativeSelect>}
          <NativeSelect aria-label="Trạng thái" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Mọi trạng thái</option>{Object.entries(USER_STATES).map(([k, s]) => <option key={k} value={k}>{s.text}</option>)}</NativeSelect>
          <h2 id="accounts" className="ml-auto self-center text-sm font-normal text-muted-foreground">{int(d.users.length)} tài khoản</h2>
        </div>
        {rows.length ? <DataTable label="Tài khoản" data={rows} rowId={(u) => u.id} columns={COLUMNS} /> : <Notice>Không có tài khoản nào khớp với bộ lọc.</Notice>}
        <p className="note">Tạo tài khoản mới chưa làm được ở đây. {me.org_id === null && "Quyền của quản trị hệ thống chỉ đổi ở nơi triển khai."}</p>
      </section>
      <Matrix d={d} />
    </>
  );
}

/** Vai trò nào có quyền gì. */
function Matrix({ d }: { d: UsersData }) {
  const roles = Object.keys(ROLES).flatMap((id) => d.roles.filter((r) => r.id === id));
  return (
    <Card>
      <CardHead title="Quyền theo vai trò" about="Một người có quyền của mọi vai trò họ giữ, thêm phần được cấp riêng, trừ phần bị chặn và phần đơn vị đã tắt." />
      <Table label="Quyền theo vai trò">
        <TableHeader><tr><TableHead>Quyền</TableHead>{roles.map((r) => <TableHead key={r.id} className="text-center first-letter:uppercase">{ROLES[r.id]}</TableHead>)}</tr></TableHeader>
        <TableBody>{d.permissions.map((p) => (
          <TableRow key={p.name}>
            <TableCell className="min-w-56">{p.description}<span className="note block">{p.name}</span></TableCell>
            {roles.map((r) => { const has = r.permissions.includes(p.name); return <TableCell key={r.id} className="text-center">{has ? <Check aria-hidden="true" className="mx-auto size-4 text-primary" /> : <Minus aria-hidden="true" className="mx-auto size-4 text-input" />}<span className="sr-only">{has ? "có" : "không"}</span></TableCell>; })}
          </TableRow>
        ))}</TableBody>
      </Table>
    </Card>
  );
}

type Way = "role" | "grant" | "deny";

function Editor({ d, u, me, reload }: { d: UsersData; u: User; me: Me; reload: () => void }) {
  const [base, setBase] = useState(u);
  const [draft, setDraft] = useState<Rights>(u);
  const [mine, setMine] = useState<number | null>(null);
  const [told, setTold] = useState(false);
  const dirty = !(["roles", "grant", "deny"] as const).every((k) => sameSet(draft[k], base[k]));
  const rebase = () => { setBase(u); setDraft(u); setMine(null); };
  const moved = u.perm_version !== base.perm_version;
  const waiting = mine !== null && u.perm_version < mine;               // đã lưu, đang chờ đọc lại: chưa cho sửa tiếp, kẻo phần sửa mới bị bỏ
  if (moved && !waiting && (!dirty || mine !== null)) rebase();          // số mới do chính mình lưu, hoặc chưa sửa gì: theo số mới. Đang sửa dở thì hỏi.

  const org = d.orgs.find((o) => o.id === base.org_id), features = base.org_id === null ? null : (org?.features ?? []);
  const next = dirty ? rightsOf(draft, d.roles, features) : base.effective, { added, removed } = between(base.effective, next);
  const fixed = base.id === me.id ? "Bạn không đổi được quyền hay trạng thái của chính mình. Nhờ một quản trị khác." : base.org_id === null ? "Quyền của quản trị hệ thống chỉ đổi ở nơi triển khai. Ở đây chỉ khóa hoặc mở được tài khoản." : null;
  const save = async (body: object) => {
    setMine((await send<{ perm_version: number }>("PATCH", `/admin/users/${encodeURIComponent(base.id)}`, { perm_version: base.perm_version, ...body })).perm_version);
    setTold(true);
  };
  const wayOf = (p: string): Way => (draft.deny.includes(p) ? "deny" : draft.grant.includes(p) ? "grant" : "role");
  const put = (p: string, way: Way) => setDraft((r) => {
    const keep = r.grant.includes(p) && !d.removable.includes(p);          // quyền do quản trị hệ thống cấp: chỉ chặn được, không gỡ được
    return { ...r, grant: way === "grant" || keep ? [...new Set([...r.grant, p])] : r.grant.filter((x) => x !== p), deny: way === "deny" ? [...new Set([...r.deny, p])] : r.deny.filter((x) => x !== p) };
  });
  const locked = base.status === "disabled", state = USER_STATES[base.status];
  const rows = d.permissions.filter((p) => p.group !== "system" || [...base.effective, ...base.grant, ...base.deny].includes(p.name) || (features === null && p.group === "system"));

  return (
    <>
      {fixed && <Notice>{fixed}</Notice>}
      {moved && dirty && <Notice kind="warning">Vừa có người khác sửa tài khoản này, nên phần bạn đang sửa không lưu được nữa. <button type="button" className="link" onClick={rebase}>Bỏ phần đang sửa và xem số mới</button></Notice>}
      <div className="grid items-start gap-4 *:min-w-0 @min-[54rem]/content:grid-cols-2">
        <Card className="space-y-4">
          <div><h2>{base.id}</h2><p className="note mt-1">{base.org_id === null ? "Toàn hệ thống" : `${org?.name ?? base.org_id}${org?.status === "locked" ? ", đơn vị đang bị khóa" : ""}`}</p></div>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1"><Status kind={state.kind}>{state.text}</Status>{base.simulated && <Origin of="simulated" />}</div>
          <p className="note">Xác thực hai lớp {base.totp_enrolled === null ? "không ghi trong hồ sơ" : base.totp_enrolled ? "đã bật" : "chưa bật"}. {base.failed_logins ? `Đăng nhập sai ${int(base.failed_logins)} lần. ` : ""}{base.last_login ? `Đăng nhập gần nhất lúc ${moment(base.last_login)}.` : "Chưa ghi lần đăng nhập nào."}</p>
          {base.id !== me.id && base.status !== "invited" && (
            <div className="space-y-2">
              <Confirm disabled={dirty || waiting} title={`${locked ? "Mở khóa" : "Khóa"} ${label(base)}?`} yes={locked ? "Mở khóa" : "Khóa tài khoản"} run={() => save({ status: locked ? "active" : "disabled" })} done={reload}
                about={locked ? <p>Người này đăng nhập lại được và có đúng các quyền đang ghi ở đây.</p> : <p>Người này bị chặn ngay ở lần bấm tiếp theo và không đăng nhập lại được. Dữ liệu và quyền của họ vẫn giữ nguyên để mở lại sau.</p>}>
                {locked ? <LockOpen aria-hidden="true" /> : <Lock aria-hidden="true" />}{locked ? "Mở khóa tài khoản" : "Khóa tài khoản"}
              </Confirm>
              {dirty && !waiting && <p className="note">Lưu hoặc bỏ phần đang sửa trước khi khóa hay mở tài khoản.</p>}
            </div>
          )}
        </Card>
        <Card>
          <fieldset disabled={!!fixed || waiting} className="space-y-4">
            <legend className="mb-4 text-base font-semibold">Vai trò</legend>
            {d.roles.filter((r) => r.assignable || base.roles.includes(r.id)).map((r) => (
              <label key={r.id} className="flex min-h-9 items-start gap-3 font-medium">
                <input type="checkbox" className="mt-0.5 size-4.5 shrink-0 accent-primary" checked={draft.roles.includes(r.id)} disabled={!r.assignable} onChange={(e) => setDraft((x) => ({ ...x, roles: e.target.checked ? [...x.roles, r.id] : x.roles.filter((y) => y !== r.id) }))} />
                <span className="first-letter:uppercase">{ROLES[r.id] ?? r.id}<span className="note block font-normal">{int(r.permissions.length)} quyền</span></span>
              </label>
            ))}
            {!draft.roles.length && <Notice kind="warning">Mỗi tài khoản cần ít nhất một vai trò.</Notice>}
          </fieldset>
        </Card>
      </div>
      <Card className="space-y-5">
        <CardHead title="Quyền" about={fixed ? "Các quyền đang có hiệu lực." : d.grantable.length ? "Bạn chỉ cấp thêm được quyền mà chính bạn đang có. Chặn thì thắng mọi vai trò và phần cấp thêm." : "Quản trị hệ thống không giữ quyền xem ca bệnh nên không cấp thêm được; việc đó do quản trị đơn vị làm. Vẫn chặn được."} />
        <Table label={`Quyền của ${label(base)}`}>
          <TableHeader><tr><TableHead>Quyền</TableHead><TableHead>Từ vai trò</TableHead><TableHead>Cài riêng</TableHead><TableHead>Kết quả</TableHead></tr></TableHeader>
          <TableBody>{rows.map((p) => {
            const from = d.roles.filter((r) => draft.roles.includes(r.id) && r.permissions.includes(p.name)).map((r) => r.id), way = wayOf(p.name), has = next.includes(p.name);
            const stuck = draft.grant.includes(p.name) && !d.removable.includes(p.name), wanted = way !== "deny" && (from.length > 0 || way === "grant");
            return (
              <TableRow key={p.name}>
                <TableCell className="min-w-56">{p.description}<span className="note block">{p.name}</span></TableCell>
                <TableCell className="min-w-32">{roleNames(from) || "không"}</TableCell>
                <TableCell className="min-w-44">{fixed ? { role: "theo vai trò", grant: "cấp thêm", deny: "chặn" }[way] : (
                  <NativeSelect aria-label={`Cài riêng: ${p.description}`} disabled={waiting} value={way} onChange={(e) => put(p.name, e.target.value as Way)}>
                    {!stuck && <option value="role">Theo vai trò</option>}
                    {(d.grantable.includes(p.name) || base.grant.includes(p.name)) && <option value="grant">{stuck ? "Do hệ thống cấp" : "Cấp thêm"}</option>}
                    <option value="deny">Chặn</option>
                  </NativeSelect>)}</TableCell>
                <TableCell className="min-w-40"><span className="inline-flex items-center gap-1.5 font-medium">{has ? <Check aria-hidden="true" className="size-4" /> : <Minus aria-hidden="true" className="size-4 text-muted-foreground" />}{has ? "Có" : "Không"}</span>
                  {!has && wanted && features && !features.includes(p.name) && <span className="note block">đơn vị đã tắt tính năng này</span>}
                  {has !== base.effective.includes(p.name) && <span className="mt-1 block"><Status>Sẽ đổi</Status></span>}</TableCell>
              </TableRow>
            );
          })}</TableBody>
        </Table>
        {!fixed && (
          <div className="flex flex-wrap items-center gap-3">
            <Confirm variant="default" disabled={!dirty || moved || waiting || !draft.roles.length} title={`Đổi quyền của ${label(base)}?`} yes="Lưu thay đổi" run={() => save({ roles: draft.roles, grant: draft.grant, deny: draft.deny })} done={reload}
              about={<><Diff added={added} removed={removed} all={d.permissions as Permission[]} gain="Sẽ có thêm" lose="Sẽ mất" />{!added.length && !removed.length && <p>Quyền có hiệu lực không đổi, chỉ đổi cách cài.</p>}<p className="note">Có hiệu lực ở lần bấm tiếp theo của người này. Thay đổi được ghi vào nhật ký kèm tên bạn.</p></>}>Xem lại và lưu</Confirm>
            <Button variant="outline" disabled={!dirty || waiting} onClick={rebase}>Bỏ thay đổi</Button>
            <p className="note" role="status">{waiting ? "Đã lưu, đang đọc lại…" : dirty ? (added.length || removed.length ? `Thêm ${added.length} quyền, bớt ${removed.length} quyền.` : "Có thay đổi, nhưng quyền có hiệu lực vẫn như cũ.") : told ? "Đã lưu." : "Chưa có thay đổi nào."}</p>
          </div>
        )}
      </Card>
    </>
  );
}
