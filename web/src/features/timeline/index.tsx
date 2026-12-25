import { useEffect, useState } from "react";
import { useRouter, useSearch } from "@tanstack/react-router";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { PatientTimeline } from "./PatientTimeline";
import { NativeSelect } from "@/components/ui/native-select";
import { request } from "@/lib/api";
import { allowed, IMAGE_PAGE } from "@/lib/pages";
import { dec } from "@/lib/format";
import type { Timeline } from "@/lib/timeline";

type Patient = { case_id: string; visits: number; ga_weeks: number | null };

export default function Page() {
  return <Gate href="/timeline/">{(me) => <Browse key={me.id} org={me.org_id!} canOpen={allowed(IMAGE_PAGE.needs, me.permissions)} />}</Gate>;
}

function Browse({ org, canOpen }: { org: string; canOpen: boolean }) {
  const { case: asked } = useSearch({ strict: false }) as { case?: string };
  const router = useRouter();
  const [patients, setPatients] = useState<Patient[] | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [data, setData] = useState<Timeline | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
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
      .then((d) => {
        setData(d);
        // người dùng có thể vừa bấm sang trang khác trong lúc chờ; đừng kéo họ quay lại
        if (router.latestLocation.pathname.startsWith("/timeline")) router.navigate({ to: "/timeline/", search: { case: picked }, replace: true, resetScroll: false, viewTransition: false });
      })
      .catch((e) => { if (!stop.signal.aborted) { setData(null); setError(e); } });
    return () => stop.abort();
  }, [picked, router]);

  return (
    <>
      <PageHead title="Dòng thời gian bệnh nhân" about="Mọi lượt khám của một bệnh nhân: nhãn, dự đoán của mô hình và các mốc." side={patients && patients.length > 0 && (
        <div className="flex max-w-full flex-wrap items-center gap-x-4 gap-y-2">
          <label className="flex max-w-full min-w-0 flex-wrap items-center gap-2 text-sm font-medium">Bệnh nhân
            <NativeSelect value={picked ?? ""} onChange={(e) => setPicked(e.target.value)}>
              {picked && !patients.some((p) => p.case_id === picked) && <option value={picked}>Ca {picked}</option>}
              {patients.map((p, i) => <option key={p.case_id} value={p.case_id}>{`Bệnh nhân ${i + 1}: ${p.visits} lượt khám${p.ga_weeks ? `, sinh ở ${dec(p.ga_weeks)} tuần` : ""}`}</option>)}
            </NativeSelect>
          </label>
          {patients.length === 100 && <span className="note">100 người có nhiều lượt khám nhất</span>}
        </div>
      )} />
      {patients?.length === 0 && !picked && <Notice>Đơn vị này không có bệnh nhân nào khám từ hai lượt trở lên, hoặc bộ dữ liệu không có mã bệnh nhân.</Notice>}
      {error ? <Problem error={error} /> : null}
      {!error && (!patients || (picked && !data)) && <Loading className="h-96" />}
      {data && <PatientTimeline key={data.visits[0]?.case_id} t={data} canOpen={canOpen} />}
    </>
  );
}
