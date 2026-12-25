import { useState } from "react";
import { Building2, ListChecks, ScrollText } from "lucide-react";
import { Grid, Stat } from "@/components/Card";
import { Notice, Origin } from "@/components/Common";
import { Pager } from "@/components/Pager";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { actionName, type AuditData, type AuditRow, type Change, fieldName, type Names, shown, withId } from "@/lib/admin";
import { int, moment } from "@/lib/format";
import { Board } from "./Board";

const NONE = { action: "", org: "", who: "" };

const Line = ({ c, names }: { c: Change; names: Names }) => (
  <li>
    <span className="font-medium">{fieldName(c.field)}: </span>
    {c.added || c.removed ? <span className="[overflow-wrap:anywhere]">{[c.added?.length && `thêm ${c.added.join(", ")}`, c.removed?.length && `bớt ${c.removed.join(", ")}`].filter(Boolean).join("; ")}</span>
      : <span className="[overflow-wrap:anywhere]">{c.field === "uploaded_by" && typeof c.to === "string" ? withId(names, c.to) : c.from === null || c.from === undefined ? shown(c.field, c.to) : `${shown(c.field, c.from)} → ${shown(c.field, c.to)}`}</span>}
  </li>
);

/** Quyền có hiệu lực đủ nói điều gì đổi; phần cấp thêm và chặn chỉ hiện khi quyền có hiệu lực không đổi. */
const useful = (r: AuditRow) => (r.changes.some((c) => c.field === "effective_mask") ? r.changes.filter((c) => c.field !== "grant_mask" && c.field !== "deny_mask") : r.changes);

export default function Audit() {
  const [page, setPage] = useState(0);
  const [f, setF] = useState(NONE);
  const [who, setWho] = useState("");
  const pick = (part: Partial<typeof NONE>) => { setF((x) => ({ ...x, ...part })); setPage(0); };
  const path = `/admin/audit?${new URLSearchParams({ page: String(page), ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) })}`;
  return (
    <Board<AuditData> href="/admin/audit/" path={path}>{(d) => {
      const last = Math.min(1000, Math.max(0, Math.ceil(d.total / d.page_size) - 1));          // API không trả trang quá 1000
      const fake = d.simulated > 0 && <Origin of="simulated" />;          // d là lần đọc được gần nhất, có thể của bộ lọc trước, nên nhãn cũng lấy từ d
      return (<>
        <Grid>
          <Stat tone="people" name={d.filtered ? "Việc khớp bộ lọc" : "Việc đã ghi"} icon={ScrollText} mark={fake} value={int(d.total)} unit="API chỉ ghi thêm, không có đường sửa hay xóa" />
          <Stat tone="people" name="Loại việc" icon={ListChecks} mark={fake} value={int(d.actions.length)} unit="từng xuất hiện trong nhật ký" />
          <Stat tone="people" name="Đơn vị" icon={Building2} mark={fake} value={int(d.orgs.length)} unit="có việc được ghi" />
        </Grid>
        <section aria-labelledby="rows" className="space-y-4">
          <form className="flex flex-wrap gap-3" onSubmit={(e) => { e.preventDefault(); pick({ who: who.trim() }); }}>
            <NativeSelect aria-label="Loại việc" value={f.action} onChange={(e) => pick({ action: e.target.value })}><option value="">Mọi việc</option>{d.actions.map((a) => <option key={a} value={a}>{actionName(a)}</option>)}</NativeSelect>
            {d.orgs.length > 1 && <NativeSelect aria-label="Đơn vị" value={f.org} onChange={(e) => pick({ org: e.target.value })}><option value="">Mọi đơn vị</option>{d.orgs.map((o) => <option key={o}>{o}</option>)}</NativeSelect>}
            <div className="flex w-full gap-2 sm:w-auto"><Input type="search" aria-label="Người làm hoặc đối tượng" placeholder="Người làm hoặc đối tượng" maxLength={80} value={who} onChange={(e) => setWho(e.target.value)} className="sm:w-64" /><Button type="submit" variant="outline">Tìm</Button></div>
            <h2 id="rows" className="sr-only">Các việc đã ghi</h2>
          </form>
          {d.rows.length === 0 ? <Notice>{d.filtered ? "Không có việc nào khớp với bộ lọc." : "Chưa có việc nào được ghi."}</Notice> : (
            <Table label="Nhật ký thay đổi" className="[&_td]:align-top">
              <TableHeader><tr><TableHead>Lúc</TableHead><TableHead>Người làm</TableHead><TableHead>Việc</TableHead><TableHead>Đổi gì</TableHead></tr></TableHeader>
              <TableBody>{d.rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="num whitespace-nowrap">{moment(r.at)}{r.simulated && <span className="block"><Origin of="simulated" /></span>}</TableCell>
                  <TableCell className="min-w-36"><span className="font-medium">{d.names[r.actor] ?? r.actor}</span>{d.names[r.actor] && <span className="note block">{r.actor}</span>}{r.approved_by && <span className="note block">{withId(d.names, r.approved_by)} duyệt</span>}</TableCell>
                  <TableCell className="min-w-48"><span className="font-medium">{actionName(r.action)}</span><span className="note block [overflow-wrap:anywhere]">{d.names[r.target] && `${d.names[r.target]}, `}{r.target}{r.org && r.org !== r.target && `, ${r.org}`}</span></TableCell>
                  <TableCell className="min-w-72"><ul className="space-y-1">{useful(r).map((c) => <Line key={c.field} c={c} names={d.names} />)}</ul>{r.reason && <p className="note mt-1">Lý do: {r.reason}</p>}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>)}
          {last > 0 && <Pager label="Nhật ký thay đổi" page={d.page} last={last} go={setPage} text={`Trang ${int(d.page + 1)} trên ${int(last + 1)}`} />}
        </section></>
      );
    }}</Board>
  );
}
