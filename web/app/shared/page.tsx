"use client";
import { useCallback, useEffect, useState } from "react";
import { Loading, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Card, CardTitle, Dial } from "@/components/Glass";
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

  const okYear = /^20\d\d$/.test(year);
  return (
    <>
      <PageHead title="Thống kê chung" about="Mỗi bảng gộp bệnh nhân của các đơn vị đã đồng ý chia sẻ. Số đếm có thêm nhiễu và ô quá ít người bị ẩn, để không suy ngược ra từng bệnh nhân." />
      {!menu && !error && <Loading className="h-72" />}
      {menu && (
        <div className="grid items-start gap-5 xl:grid-cols-[28fr_72fr] xl:gap-4">
          <Card>
            <CardTitle>Ngân sách ε</CardTitle>
            <Dial value={menu.epsilon_remaining} top={menu.epsilon_budget} label={`Còn ${eps(menu.epsilon_remaining)} trên ${eps(menu.epsilon_budget)} ε trong tháng này`}><span className="num">{eps(menu.epsilon_remaining)}</span></Dial>
            <p className="mt-2 text-center text-sm">còn trên <span className="num">{eps(menu.epsilon_budget)}</span> ε trong tháng này</p>
            <p className="note mt-4">ε là ngân sách riêng tư: mỗi bảng trừ một lần trong tháng, bảng theo tháng tính riêng từng năm. Mở lại bảng đã hỏi thì không mất thêm và số không đổi.</p>
          </Card>
          <div className="min-w-0 space-y-4">
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {menu.templates.map((t, i) => (
                <li key={t.id}>
                  <Card turn={i + 1} className="flex h-full flex-col gap-4">
                    <CardTitle className="!mb-0">{t.title}</CardTitle>
                    {t.needs_year && (
                      <div>
                        <label className="flex flex-wrap items-center gap-2 text-sm font-medium">Năm
                          <input inputMode="numeric" value={year} maxLength={4} aria-invalid={!okYear} aria-describedby={okYear ? undefined : "year-error"} onChange={(e) => setYear(e.target.value)}
                            className="num h-10 w-20 rounded-full border border-input bg-card px-4 text-sm aria-invalid:border-error pointer-coarse:h-11" />
                        </label>
                        {!okYear && <p id="year-error" className="mt-1 text-sm text-error">Nhập năm từ 2000 đến 2099, ví dụ 2022.</p>}
                      </div>
                    )}
                    <Button variant={table?.template === t.id ? "outline" : "default"} className="mt-auto self-start" disabled={busy !== "" || (t.needs_year && !okYear)} onClick={() => ask(t.id, t.needs_year)}>
                      {busy === t.id ? "Đang tính…" : `Xem bảng (trừ ${eps(t.epsilon)} ε)`}
                    </Button>
                    {error && asked === t.id ? <Problem error={error} /> : null}
                  </Card>
                </li>
              ))}
            </ul>
            {table && <SharedTable table={table} title={menu?.templates.find((t) => t.id === table.template)?.title ?? ""} note={menu?.templates.find((t) => t.id === table.template)?.note} />}
          </div>
        </div>
      )}
      {error && !(menu && asked) ? <Problem error={error} /> : null}
    </>
  );
}
