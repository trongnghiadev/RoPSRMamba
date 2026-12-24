"use client";
import { useCallback, useEffect, useState } from "react";
import { Gate, Problem } from "@/components/Gate";
import { SharedTable } from "@/components/SharedTable";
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
      <h1>Thống kê chung</h1>
      <p className="lead">Mỗi bảng gộp bệnh nhân của các đơn vị đã đồng ý chia sẻ. Số đếm có thêm nhiễu và ô quá ít người bị ẩn, để không suy ngược ra từng bệnh nhân.</p>
      {!menu && !error && <p className="muted">Đang tải…</p>}
      {menu && (
        <>
          <section className="budget" aria-label="Ngân sách ε">
            <p>Còn <strong>{eps(menu.epsilon_remaining)}</strong> trên {eps(menu.epsilon_budget)} ε trong tháng này</p>
            <meter min={0} max={menu.epsilon_budget} value={menu.epsilon_remaining}>{eps(menu.epsilon_remaining)}</meter>
            <p className="muted">Mỗi bảng trừ ε một lần trong tháng; bảng theo tháng tính riêng từng năm. Mở lại bảng đã hỏi thì không mất thêm và số không đổi.</p>
          </section>
          <ul className="ask">
            {menu.templates.map((t) => (
              <li key={t.id}>
                <div><h2>{t.title}</h2>
                  {t.needs_year && <label>Năm <input inputMode="numeric" value={year} maxLength={4} aria-invalid={!okYear} onChange={(e) => setYear(e.target.value)} />{!okYear && <span className="muted"> Nhập năm từ 2000 đến 2099</span>}</label>}
                </div>
                <button type="button" disabled={busy !== "" || (t.needs_year && !okYear)} onClick={() => ask(t.id, t.needs_year)}>
                  {busy === t.id ? "Đang tính…" : `Xem bảng (${eps(t.epsilon)} ε)`}
                </button>
                {error && asked === t.id ? <Problem error={error} /> : null}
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
