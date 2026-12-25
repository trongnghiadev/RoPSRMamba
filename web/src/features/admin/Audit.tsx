import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Notice, Origin } from "@/components/Common";
import { Card } from "@/components/Glass";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { actionName, type AuditData, type AuditRow, type Change, fieldName, shown } from "@/lib/admin";
import { int, moment } from "@/lib/format";
import { Board } from "./Board";

const NONE = { action: "", org: "", who: "" };

const Line = ({ c }: { c: Change }) => (
  <li>
    <span className="font-medium">{fieldName(c.field)}: </span>
    {c.added || c.removed ? <span className="[overflow-wrap:anywhere]">{[c.added?.length && `thêm ${c.added.join(", ")}`, c.removed?.length && `bớt ${c.removed.join(", ")}`].filter(Boolean).join("; ")}</span>
      : <span className="[overflow-wrap:anywhere]">{c.from === null || c.from === undefined ? shown(c.field, c.to) : `${shown(c.field, c.from)} → ${shown(c.field, c.to)}`}</span>}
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
      const last = Math.max(0, Math.ceil(d.total / d.page_size) - 1);
      return (
        <Card flat aria-labelledby="rows" className="space-y-4">
          <h2 id="rows">{int(d.total)} việc đã ghi</h2>
          <form className="flex flex-wrap gap-3" onSubmit={(e) => { e.preventDefault(); pick({ who: who.trim() }); }}>
            <NativeSelect aria-label="Loại việc" value={f.action} onChange={(e) => pick({ action: e.target.value })}><option value="">Mọi việc</option>{d.actions.map((a) => <option key={a} value={a}>{actionName(a)}</option>)}</NativeSelect>
            {d.orgs.length > 1 && <NativeSelect aria-label="Đơn vị" value={f.org} onChange={(e) => pick({ org: e.target.value })}><option value="">Mọi đơn vị</option>{d.orgs.map((o) => <option key={o}>{o}</option>)}</NativeSelect>}
            <div className="flex w-full gap-2 sm:w-auto"><Input type="search" aria-label="Người làm hoặc đối tượng" placeholder="Người làm hoặc đối tượng" maxLength={80} value={who} onChange={(e) => setWho(e.target.value)} className="sm:w-64" /><Button type="submit" variant="outline">Tìm</Button></div>
          </form>
          {d.rows.length === 0 ? <Notice>{f.action || f.org || f.who ? "Không có việc nào khớp với bộ lọc." : "Chưa có việc nào được ghi."}</Notice> : (
            <Table label="Nhật ký thay đổi" className="[&_td]:align-top">
              <TableHeader><tr><TableHead>Lúc</TableHead><TableHead>Người làm</TableHead><TableHead>Việc</TableHead><TableHead>Đổi gì</TableHead></tr></TableHeader>
              <TableBody>{d.rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="num min-w-28">{moment(r.at)}{r.simulated && <span className="block"><Origin of="simulated" /></span>}</TableCell>
                  <TableCell className="min-w-36"><span className="font-medium">{r.actor}</span>{r.approved_by && <span className="note block">{r.approved_by} duyệt</span>}</TableCell>
                  <TableCell className="min-w-48"><span className="font-medium">{actionName(r.action)}</span><span className="note block [overflow-wrap:anywhere]">{r.target}{r.org && r.org !== r.target && `, ${r.org}`}</span></TableCell>
                  <TableCell className="min-w-72"><ul className="space-y-1">{useful(r).map((c) => <Line key={c.field} c={c} />)}</ul>{r.reason && <p className="note mt-1">Lý do: {r.reason}</p>}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>)}
          {last > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="note" aria-live="polite">Trang {int(d.page + 1)} trên {int(last + 1)}</p>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" aria-disabled={page === 0} className="aria-disabled:opacity-60" onClick={() => page > 0 && setPage(page - 1)}><ChevronLeft aria-hidden="true" />Trang trước</Button>
                <Button variant="outline" size="sm" aria-disabled={page >= last} className="aria-disabled:opacity-60" onClick={() => page < last && setPage(page + 1)}>Trang sau<ChevronRight aria-hidden="true" /></Button>
              </div>
            </div>)}
          <p className="note">Nhật ký chỉ ghi thêm; API không có đường sửa hay xóa.</p>
        </Card>
      );
    }}</Board>
  );
}
