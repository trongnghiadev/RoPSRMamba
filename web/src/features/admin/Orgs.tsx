import { useState } from "react";
import { useSearch } from "@tanstack/react-router";
import { Building2, Lock, LockOpen, UsersRound } from "lucide-react";
import { Fact, Notice, Origin, Status } from "@/components/Common";
import { Confirm } from "@/components/Confirm";
import { Card, CardHead, Chip, Grid, Stat } from "@/components/Card";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { between, GROUPS, type Org, type OrgsData, type Permission } from "@/lib/admin";
import { send } from "@/lib/api";
import { int } from "@/lib/format";
import { Board } from "./Board";
import { Diff } from "./Rights";

const HREF = "/admin/orgs/";
export const orgHref = (id: string) => `${HREF}?id=${encodeURIComponent(id)}`;
const State = ({ o }: { o: Org }) => (o.status === "active" ? <Status kind="success">Đang mở</Status> : <Status>Đã khóa</Status>);

export default function Orgs() {
  const { id } = useSearch({ strict: false }) as { id?: string };
  return (
    <Board<OrgsData> href={HREF} path="/admin/orgs" title={id} about={id ? "Tính năng được bật và trạng thái của đơn vị này." : undefined} back={id && <Link href={HREF} className="link">Đơn vị</Link>}>
      {(d, reload) => {
        const o = d.orgs.find((x) => x.id === id);
        if (id) return o ? <Editor key={id} d={d} o={o} reload={reload} /> : <Notice>Không có đơn vị này.</Notice>;
        const open = d.orgs.filter((x) => x.status === "active"), shut = d.orgs.filter((x) => x.status === "locked"), fake = (list: Org[]) => list.some((x) => x.simulated) && <Origin of="simulated" />;
        return (
          <>
            <Grid>
              <Stat tone="people" name="Đơn vị đang mở" icon={Building2} mark={fake(open)} value={int(open.length)} unit={`trên ${int(d.orgs.length)} đơn vị`} />
              <Stat tone="people" name="Đơn vị đã khóa" icon={Lock} mark={fake(shut)} value={int(shut.length)} unit="mọi tài khoản của đơn vị không vào được" />
              <Stat tone="people" name="Tài khoản đang dùng" icon={UsersRound} mark={fake(open)} value={int(open.reduce((n, x) => n + x.active_users, 0))} unit={`trên ${int(d.orgs.reduce((n, x) => n + x.users, 0))} tài khoản của các đơn vị`} />
            </Grid>
            <ul className="grid gap-4 *:min-w-0 @2xl/content:grid-cols-2 @min-[60rem]/content:grid-cols-3">{d.orgs.map((x) => (
              <li key={x.id}>
                <Card className="relative flex h-full flex-col transition-colors hover:border-input has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-offset-2 has-[a:focus-visible]:outline-ring">
                  <div className="mb-4 flex items-start justify-between gap-3"><Chip className="size-10"><Building2 /></Chip><State o={x} /></div>
                  <h2 className="[overflow-wrap:anywhere]"><Link href={orgHref(x.id)} className="outline-none after:absolute after:inset-0 after:rounded-xl">{x.id}</Link></h2>
                  <p className="note mt-1">{x.name}{x.simulated && <>, <span className="relative z-1"><Origin of="simulated" /></span></>}</p>
                  <p className="mt-4"><b className="num">{int(x.active_users)}</b> tài khoản đang dùng<br /><b className="num">{int(x.features.length)}</b> trên {int(d.permissions.length)} tính năng bật</p>
                </Card>
              </li>
            ))}</ul>
            <p className="note">Tạo đơn vị mới chưa làm được ở đây.</p>
          </>
        );
      }}
    </Board>
  );
}

function Editor({ d, o, reload }: { d: OrgsData; o: Org; reload: () => void }) {
  const [base, setBase] = useState(o);
  const [on, setOn] = useState(o.features);
  const [saved, setSaved] = useState(false);
  const [told, setTold] = useState(false);
  const { added, removed } = between(base.features, on), dirty = added.length + removed.length > 0;
  const rebase = () => { setBase(o); setOn(o.features); setSaved(false); };
  const moved = o.version !== base.version;
  if (moved && (!dirty || saved)) rebase();
  const waiting = saved && !moved;               // đã lưu, đang chờ đọc lại: chưa cho sửa tiếp, kẻo phần sửa mới bị bỏ
  const save = async (body: object) => { await send("PATCH", `/admin/orgs/${encodeURIComponent(base.id)}`, { version: base.version, ...body }); setSaved(true); setTold(true); };
  const locked = base.status === "locked";
  return (
    <>
      {moved && dirty && !saved && <Notice kind="warning">Vừa có người khác sửa đơn vị này, nên phần bạn đang sửa không lưu được nữa. <button type="button" className="link" onClick={rebase}>Bỏ phần đang sửa và xem số mới</button></Notice>}
      <div className="grid items-start gap-4 *:min-w-0 @min-[54rem]/content:grid-cols-[2fr_3fr]">
        <Card className="space-y-4">
          <h2>{base.name}</h2>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1"><State o={base} />{base.simulated && <Origin of="simulated" />}</div>
          <dl className="grid gap-4">
            <Fact name="Tài khoản">{int(o.active_users)} đang dùng trên {int(o.users)}</Fact>
            <Fact name="Góp số vào thống kê chung">{base.share_aggregate ? "Có" : "Không"}</Fact>
            <Fact name="Giữ dữ liệu">{base.retention_days === null ? "không ghi" : `${int(base.retention_days)} ngày`}</Fact>
          </dl>
          <Confirm disabled={dirty || waiting} title={locked ? `Mở ${base.id}?` : `Khóa ${base.id}?`} yes={locked ? "Mở đơn vị" : "Khóa đơn vị"} run={() => save({ status: locked ? "active" : "locked" })} done={reload}
            about={locked ? <p>{int(o.active_users)} tài khoản của đơn vị đăng nhập lại được.</p> : <p>{int(o.active_users)} tài khoản của đơn vị bị chặn ngay và không đăng nhập lại được cho tới khi mở. Ca bệnh, ảnh và kết quả vẫn giữ nguyên.</p>}>
            {locked ? <LockOpen aria-hidden="true" /> : <Lock aria-hidden="true" />}{locked ? "Mở đơn vị" : "Khóa đơn vị"}
          </Confirm>
          {dirty && !waiting && <p className="note">Lưu hoặc bỏ phần đang sửa trước khi khóa hay mở đơn vị.</p>}
        </Card>
        <Card className="space-y-6">
          <CardHead title="Tính năng" about="Tắt một tính năng thì mọi người trong đơn vị mất quyền đó, dù vai trò của họ có. Bật chỉ mở đường cho vai trò, không tự cấp quyền cho ai." />
          {(["clinical", "org_admin", "system"] as const).map((g) => {
            const list = d.permissions.filter((p: Permission) => p.group === g);
            return list.length > 0 && (
              <fieldset key={g} disabled={waiting}>
                <legend className="mb-2 font-semibold">{g === "system" ? "Liên đơn vị" : GROUPS[g]}</legend>
                <div className="grid gap-x-6 gap-y-1 @4xl/content:grid-cols-2">{list.map((p) => (
                  <label key={p.name} className="flex min-h-11 items-start gap-3 py-1.5">
                    <input type="checkbox" className="mt-0.5 size-4.5 shrink-0 accent-primary" checked={on.includes(p.name)} onChange={(e) => setOn((x) => (e.target.checked ? [...x, p.name] : x.filter((y) => y !== p.name)))} />
                    <span>{p.description}<span className="note block">{p.name}</span></span>
                  </label>
                ))}</div>
              </fieldset>
            );
          })}
          <div className="flex flex-wrap items-center gap-3">
            <Confirm variant="default" disabled={!dirty || moved || waiting} title={`Đổi tính năng của ${base.id}?`} yes="Lưu thay đổi" run={() => save({ features: on })} done={reload}
              about={<><Diff added={added} removed={removed} all={d.permissions} gain="Sẽ bật" lose="Sẽ tắt" /><p className="note">Quyền của {int(o.users)} tài khoản được tính lại ngay. Thay đổi được ghi vào nhật ký kèm tên bạn.</p></>}>Xem lại và lưu</Confirm>
            <Button variant="outline" disabled={!dirty || waiting} onClick={rebase}>Bỏ thay đổi</Button>
            <p className="note" role="status">{waiting ? "Đã lưu, đang đọc lại…" : dirty ? `Bật thêm ${added.length}, tắt ${removed.length} tính năng.` : told ? "Đã lưu." : "Chưa có thay đổi nào."}</p>
          </div>
        </Card>
      </div>
    </>
  );
}
