"use client";
import { useCallback, useEffect, useState } from "react";
import { Loading, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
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
        <>
          <section aria-label="Ngân sách ε">
            <p>Còn <strong className="num text-2xl font-semibold">{eps(menu.epsilon_remaining)}</strong> trên <span className="num">{eps(menu.epsilon_budget)}</span> ε trong tháng này</p>
            <div className="my-2 h-3 w-full max-w-sm overflow-hidden rounded-full border border-input bg-card" aria-hidden="true">
              <div className="h-full bg-chart-1" style={{ width: `${menu.epsilon_budget > 0 ? Math.max(0, Math.min(100, (menu.epsilon_remaining / menu.epsilon_budget) * 100)) : 0}%` }} />
            </div>
            <p className="note">ε là ngân sách riêng tư: mỗi bảng trừ một lần trong tháng, bảng theo tháng tính riêng từng năm. Mở lại bảng đã hỏi thì không mất thêm và số không đổi.</p>
          </section>
          <ul className="my-6 divide-y border-y">
            {menu.templates.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-4">
                <div className="min-w-0 flex-[1_1_280px]">
                  <h2 className="text-base">{t.title}</h2>
                  {t.needs_year && (
                    <div className="mt-2">
                      <label className="flex flex-wrap items-center gap-2 text-sm font-medium">Năm
                        <input inputMode="numeric" value={year} maxLength={4} aria-invalid={!okYear} aria-describedby={okYear ? undefined : "year-error"} onChange={(e) => setYear(e.target.value)}
                          className="num h-10 w-20 rounded-md border border-input bg-card px-3 text-sm aria-invalid:border-error pointer-coarse:h-11" />
                      </label>
                      {!okYear && <p id="year-error" className="mt-1 text-sm text-error">Nhập năm từ 2000 đến 2099, ví dụ 2022.</p>}
                    </div>
                  )}
                </div>
                <Button variant="secondary" disabled={busy !== "" || (t.needs_year && !okYear)} onClick={() => ask(t.id, t.needs_year)}>
                  {busy === t.id ? "Đang tính…" : `Xem bảng (trừ ${eps(t.epsilon)} ε)`}
                </Button>
                {error && asked === t.id ? <div className="basis-full"><Problem error={error} /></div> : null}
              </li>
            ))}
          </ul>
        </>
      )}
      {error && !(menu && asked) ? <Problem error={error} /> : null}
      {table && <SharedTable table={table} title={menu?.templates.find((t) => t.id === table.template)?.title ?? ""} note={menu?.templates.find((t) => t.id === table.template)?.note} />}
    </>
  );
}
