"use client";
import { useCallback, useEffect, useState } from "react";
import { Loading, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Card, CardTitle, Meter, Num } from "@/components/Glass";
import { SharedTable } from "@/components/SharedTable";
import { Button } from "@/components/ui/button";
import { request } from "@/lib/api";
import { eps, type Menu, type Table } from "@/lib/shared";

export default function Page() {
  return <Gate href="/shared/">{() => <Shared />}</Gate>;
}

function Shared() {
  const [menu, setMenu] = useState<Menu | null>(null);
  const [table, setTable] = useState<Table | null>(null);
  const [year, setYear] = useState("2022");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [asked, setAsked] = useState("");
  const [hover, setHover] = useState(""), [focus, setFocus] = useState("");             // bảng đang trỏ vào hoặc đang có tiêu điểm, để xem trước phần ε bị trừ
  const load = useCallback(() => request<Menu>("/stats/shared").then(setMenu), []);
  useEffect(() => { load().catch(setError); }, [load]);

  async function ask(id: string, needsYear: boolean) {
    setBusy(id);
    setAsked(id);
    setError(null);
    try {
      setTable(await request<Table>(`/stats/shared/${id}${needsYear ? `?year=${Number(year)}` : ""}`, { method: "POST" }));
    } catch (e) {
      setError(e);
    }
    await load().catch(() => {});       // số dư có thể đã đổi kể cả khi câu hỏi lỗi
    setBusy("");
  }

  const seen = busy ? undefined : menu?.templates.find((t) => t.id === (hover || focus));
  const open = !!seen && table?.template === seen.id && (!seen.needs_year || table.year === Number(year));
  const short = !!seen && !!menu && seen.epsilon > menu.epsilon_remaining + 1e-9;
  const okYear = /^20\d\d$/.test(year);
  return (
    <>
      <PageHead title="Thống kê chung" about="Mỗi bảng gộp bệnh nhân của các đơn vị đã đồng ý chia sẻ. Số đếm có thêm nhiễu và ô quá ít người bị ẩn, để không suy ngược ra từng bệnh nhân." />
      {!menu && !error && <Loading className="h-72" />}
      {menu && (
        <div className="space-y-5 xl:space-y-4">
          <div className="grid gap-5 xl:grid-cols-[38fr_62fr] xl:gap-4">
            <Card flat>
              <CardTitle>Ngân sách ε tháng này</CardTitle>
              <p className="text-[2.5rem] leading-none font-medium tracking-tight"><Num value={menu.epsilon_remaining} show={eps} /> <span className="text-base font-normal tracking-normal text-muted-foreground">còn trên {eps(menu.epsilon_budget)} ε</span></p>
              <div className="mt-5"><Meter value={menu.epsilon_remaining} top={menu.epsilon_budget} spend={seen && !open && !short ? seen.epsilon : 0} label={`Còn ${eps(menu.epsilon_remaining)} trên ${eps(menu.epsilon_budget)} ε trong tháng này`} /></div>
              <p id="spend" className="mt-3 min-h-12 text-sm">{!seen ? "Mỗi bảng trừ một phần ngân sách, số ε ghi trên nút."
                : open ? "Bảng này đang mở, xem lại không mất thêm ε."
                : short ? "Không đủ ε cho bảng này, trừ khi bảng đã được hỏi trong tháng."
                : `Còn ${eps(menu.epsilon_remaining - seen.epsilon)} ε sau bảng này. Nếu bảng đã được hỏi trong tháng thì không mất thêm.`}</p>
              <p className="note mt-3">ε là ngân sách riêng tư: mỗi bảng trừ một lần trong tháng, bảng theo tháng tính riêng từng năm. Mở lại bảng đã hỏi thì số không đổi.</p>
            </Card>
            <Card flat turn={1} aria-labelledby="tables">
              <h2 id="tables">Chọn bảng</h2>
              <ul className="mt-2 divide-y">
                {menu.templates.map((t) => (
                  <li key={t.id} className="flex flex-wrap items-center gap-x-6 gap-y-3 py-4 last:pb-0" onPointerEnter={() => setHover(t.id)} onPointerLeave={() => setHover("")} onFocus={() => setFocus(t.id)} onBlur={() => setFocus("")}>
                    <h3 className="min-w-48 flex-1">{t.title}</h3>
                    {t.needs_year && (
                      <div>
                        <label className="flex flex-wrap items-center gap-2 text-sm font-medium">Năm
                          <input inputMode="numeric" value={year} maxLength={4} aria-invalid={!okYear} aria-describedby={okYear ? undefined : "year-error"} onChange={(e) => setYear(e.target.value)}
                            className="num h-10 w-20 rounded-full border border-input bg-card px-4 text-sm aria-invalid:border-error pointer-coarse:h-11" />
                        </label>
                        {!okYear && <p id="year-error" className="mt-1 text-sm text-error">Nhập năm từ 2000 đến 2099, ví dụ 2022.</p>}
                      </div>
                    )}
                    <Button variant={table?.template === t.id ? "outline" : "default"} aria-describedby="spend" disabled={busy !== "" || (t.needs_year && !okYear)} onClick={() => ask(t.id, t.needs_year)}>
                      {busy === t.id ? "Đang tính…" : `Xem bảng (trừ ${eps(t.epsilon)} ε)`}
                    </Button>
                    {error && asked === t.id ? <div className="w-full"><Problem error={error} /></div> : null}
                  </li>
                ))}
              </ul>
            </Card>
          </div>
          {table && <SharedTable table={table} title={menu.templates.find((t) => t.id === table.template)?.title ?? ""} note={menu.templates.find((t) => t.id === table.template)?.note} />}
        </div>
      )}
      {error && !(menu && asked) ? <Problem error={error} /> : null}
    </>
  );
}
