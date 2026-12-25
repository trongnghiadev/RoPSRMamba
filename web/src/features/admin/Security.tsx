import { Notice, Status } from "@/components/Common";
import { Card } from "@/components/Glass";
import { Link } from "@/components/Link";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CHECKS, LEVELS, type SecurityData } from "@/lib/admin";
import { int, moment } from "@/lib/format";
import { Board, Stat } from "./Board";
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
          <div className="flex flex-wrap gap-4 *:min-w-0 *:flex-[1_1_15rem]">
            <Stat turn={0} name="Cần sửa" value={int(n("bad"))} unit={n("bad") ? "điều sai với quy tắc phân quyền" : "không có gì sai với quy tắc phân quyền"} />
            <Stat turn={1} name="Nên xem" value={int(n("warn"))} unit="điều chưa sai nhưng làm hệ thống yếu đi" />
            <Stat turn={2} name="Tài khoản đang dùng" value={int(d.accounts.active)} unit={`trên ${int(d.accounts.total)} tài khoản, ${int(d.accounts.system)} người là quản trị hệ thống`} />
          </div>
          <Card flat turn={3} className="space-y-4">
            <h2>Các điều đã kiểm</h2>
            <ul className="space-y-3">{[...d.checks].sort((a, b) => ORDER[a.state] - ORDER[b.state]).map((c) => {
              const k = CHECKS[c.id], to = k && TO[k.of];
              return (
                <li key={c.id} className="inset rounded-lg px-4 py-3.5">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5"><h3>{k?.name ?? c.id}</h3><Status kind={LEVELS[c.state].kind}>{LEVELS[c.state].text}</Status></div>
                  <p className="mt-1.5 max-w-[80ch]">{c.state === "ok" ? k?.good : k?.bad}</p>
                  {c.who.length > 0 && to && <p className="mt-1.5 flex flex-wrap gap-x-4">{c.who.map((w) => <Link key={w} href={to(w)} className="link inline-flex min-h-7 items-center [overflow-wrap:anywhere]">{w}</Link>)}</p>}
                </li>
              );
            })}</ul>
            <p className="note">Chỉ kiểm được những gì có trong database. Khóa truy cập AWS, mạng, sao lưu và lỗ hổng phần mềm chưa được kiểm ở đây.</p>
          </Card>
          <Card flat turn={4} className="space-y-4">
            <h2>Quyền hỗ trợ đang mở</h2>
            {d.support.length === 0 ? <p>Không đơn vị nào đang mở dữ liệu cho người hỗ trợ.</p> : (
              <Table label="Quyền hỗ trợ đang mở">
                <TableHeader><tr><TableHead>Người hỗ trợ</TableHead><TableHead>Đơn vị cho phép</TableHead><TableHead>Lý do</TableHead><TableHead>Người cho phép</TableHead><TableHead>Hết hạn</TableHead></tr></TableHeader>
                <TableBody>{d.support.map((s) => <TableRow key={s.org + s.user}><TableCell className="font-medium">{s.user}</TableCell><TableCell>{s.org}</TableCell><TableCell className="min-w-52">{s.reason}<span className="note block">{s.permissions.join(", ")}</span></TableCell><TableCell>{s.by}</TableCell><TableCell className="num min-w-28">{moment(s.until)}</TableCell></TableRow>)}</TableBody>
              </Table>)}
            <Notice>Quyền hỗ trợ mới chỉ được ghi lại. API chưa mở ca bệnh theo quyền này, nên người hỗ trợ hiện vẫn không xem được ca nào.</Notice>
          </Card>
        </>
      );
    }}</Board>
  );
}
