import { ShieldAlert, TriangleAlert, UsersRound } from "lucide-react";
import { Notice, Origin, Status } from "@/components/Common";
import { Card, CardHead, Grid, Rows, Stat, alarm } from "@/components/Card";
import { Link } from "@/components/Link";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CHECKS, LEVELS, nameOf, type SecurityData } from "@/lib/admin";
import { int, moment } from "@/lib/format";
import { Board } from "./Board";
import { orgHref } from "./Orgs";
import { userHref } from "./Users";

const ORDER = { bad: 0, warn: 1, ok: 2 };
const TO = { user: userHref, org: orgHref, model: () => "/admin/models/", text: null };

export default function Security() {
  return (
    <Board<SecurityData> href="/admin/security/" path="/admin/security">{(d) => {
      const n = (s: "ok" | "warn" | "bad") => d.checks.filter((c) => c.state === s).length;
      return (
        <>
          <Grid>
            <Stat tone={alarm(n("bad"))} name="Cần sửa" icon={ShieldAlert} value={int(n("bad"))} unit={n("bad") ? "điều sai với quy tắc phân quyền" : "không có gì sai với quy tắc phân quyền"} />
            <Stat tone={alarm(n("warn"))} name="Nên xem" icon={TriangleAlert} value={int(n("warn"))} unit="điều chưa sai nhưng làm hệ thống yếu đi" />
            <Stat tone="people" name="Tài khoản đang dùng" icon={UsersRound} mark={d.accounts.simulated > 0 && <Origin of="simulated" />} value={int(d.accounts.active)} unit={`trên ${int(d.accounts.total)} tài khoản, ${int(d.accounts.system)} người là quản trị hệ thống`} />
          </Grid>
          <Card>
            <CardHead title="Các điều đã kiểm" about="Chỉ kiểm được những gì có trong database. Khóa truy cập AWS, mạng, sao lưu và lỗ hổng phần mềm chưa được kiểm ở đây." />
            <Rows>{[...d.checks].sort((a, b) => ORDER[a.state] - ORDER[b.state]).map((c) => {
              const k = CHECKS[c.id], to = k && TO[k.of];
              return (
                <li key={c.id} className="grid gap-x-8 gap-y-1 @3xl/content:grid-cols-[1fr_9rem]">
                  <h3 className="@3xl/content:col-start-1">{k?.name ?? c.id}</h3>
                  <div className="@3xl/content:col-start-2 @3xl/content:row-start-1"><Status kind={LEVELS[c.state].kind}>{LEVELS[c.state].text}</Status></div>
                  <div className="@3xl/content:col-start-1"><p className="note">{c.state === "ok" ? k?.good : k?.bad}</p>
                    {c.who.length > 0 && to && <p className="mt-1 flex flex-wrap gap-x-4 text-sm">{c.who.map((w) => <Link key={w} href={to(w)} className="link inline-flex min-h-6 items-center [overflow-wrap:anywhere]">{nameOf(d.names, w)}</Link>)}</p>}</div>
                </li>
              );
            })}</Rows>
          </Card>
          <Card className="space-y-5">
            <CardHead title="Quyền hỗ trợ đang mở" />
            {d.support.length === 0 ? <p>Không đơn vị nào đang mở dữ liệu cho người hỗ trợ.</p> : (
              <Table label="Quyền hỗ trợ đang mở">
                <TableHeader><tr><TableHead>Người hỗ trợ</TableHead><TableHead>Đơn vị cho phép</TableHead><TableHead>Lý do</TableHead><TableHead>Người cho phép</TableHead><TableHead>Hết hạn</TableHead></tr></TableHeader>
                <TableBody>{d.support.map((s) => <TableRow key={s.org + s.user}><TableCell className="font-medium">{nameOf(d.names, s.user)}</TableCell><TableCell>{s.org}</TableCell><TableCell className="min-w-52">{s.reason}<span className="note block">{s.permissions.join(", ")}</span></TableCell><TableCell>{nameOf(d.names, s.by)}</TableCell><TableCell className="num min-w-28">{moment(s.until)}</TableCell></TableRow>)}</TableBody>
              </Table>)}
            <Notice>Quyền hỗ trợ mới chỉ được ghi lại. API chưa mở ca bệnh theo quyền này, nên người hỗ trợ hiện vẫn không xem được ca nào.</Notice>
          </Card>
        </>
      );
    }}</Board>
  );
}
