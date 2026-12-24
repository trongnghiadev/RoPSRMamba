"use client";
import { useEffect, useState } from "react";
import { Gate, Problem } from "@/components/Gate";
import { PatientTimeline } from "@/components/PatientTimeline";
import { request } from "@/lib/api";
import { allowed, IMAGE_PAGE } from "@/lib/pages";
import { dec } from "@/lib/format";
import type { Timeline } from "@/lib/timeline";

type Patient = { case_id: string; visits: number; ga_weeks: number | null };

export default function Page() {
  return <Gate href="/timeline/">{(me) => <Browse key={me.id} org={me.org_id!} canOpen={allowed(IMAGE_PAGE.needs, me.permissions)} />}</Gate>;
}

function Browse({ org, canOpen }: { org: string; canOpen: boolean }) {
  const [patients, setPatients] = useState<Patient[] | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [data, setData] = useState<Timeline | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    const asked = new URLSearchParams(location.search).get("case");
    request<Patient[]>(`/orgs/${encodeURIComponent(org)}/patients?min_visits=2&limit=100`)
      .then((p) => { setPatients(p); setPicked(asked ?? p[0]?.case_id ?? null); })
      .catch(setError);
  }, [org]);

  useEffect(() => {
    if (!picked) return;
    const stop = new AbortController();
    setError(null);
    setData(null);          // không để hình của người trước nằm dưới tên người mới
    request<Timeline>(`/cases/${encodeURIComponent(picked)}/timeline`, { signal: stop.signal })
      .then((d) => { setData(d); history.replaceState(null, "", `?case=${encodeURIComponent(picked)}`); })
      .catch((e) => { if (!stop.signal.aborted) { setData(null); setError(e); } });
    return () => stop.abort();
  }, [picked]);

  return (
    <>
      <h1>Dòng thời gian bệnh nhân</h1>
      {patients && patients.length > 0 && (
        <div className="filters">
          <label>Bệnh nhân{" "}
            <select value={picked ?? ""} onChange={(e) => setPicked(e.target.value)}>
              {picked && !patients.some((p) => p.case_id === picked) && <option value={picked}>Ca {picked}</option>}
              {patients.map((p, i) => <option key={p.case_id} value={p.case_id}>{`Bệnh nhân ${i + 1}: ${p.visits} lượt khám${p.ga_weeks ? `, sinh ở ${dec(p.ga_weeks)} tuần` : ""}`}</option>)}
            </select>
          </label>
          {patients.length === 100 && <span className="muted">100 người có nhiều lượt khám nhất</span>}
        </div>
      )}
      {patients?.length === 0 && !picked && <p>Đơn vị này không có bệnh nhân nào khám từ hai lượt trở lên, hoặc bộ dữ liệu không có mã bệnh nhân.</p>}
      {error ? <Problem error={error} /> : null}
      {!error && (!patients || (picked && !data)) && <p className="muted">Đang tải…</p>}
      {data && <PatientTimeline key={data.visits[0]?.case_id} t={data} canOpen={canOpen} />}
    </>
  );
}
