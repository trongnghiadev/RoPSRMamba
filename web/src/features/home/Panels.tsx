import { cn } from "cn";
import { Loading, Origin } from "@/components/Common";
import { Card, CardHead, Chip, Rows } from "@/components/Card";
import { Problem } from "@/components/Gate";
import { Link } from "@/components/Link";
import { Daily } from "@/features/admin/Jobs";
import { Ratios } from "@/features/drift/DriftFeature";
import { actionName, type AuditData, type JobsData, nameOf } from "@/lib/admin";
import { type DriftData, ranked } from "@/lib/drift";
import { initials, int, moment } from "@/lib/format";
import { useGet } from "@/lib/image";
import { allowed, PAGES } from "@/lib/pages";
import type { Me } from "@/lib/session";

const All = ({ href, children }: { href: string; children: string }) => <Link href={href} className="link text-sm">{children}</Link>;

/** Số job của 30 ngày gần nhất. */
function Jobs30() {
  const { data, error } = useGet<JobsData>("/admin/jobs?days=30");
  if (error) return <Card><CardHead title="Số job mỗi ngày" /><Problem error={error} /></Card>;
  if (!data) return <Loading className="h-96" />;
  if (!data.total) return <Card><CardHead title="Số job mỗi ngày" side={<All href="/admin/jobs/">Xem job</All>} /><p>Không có job nào trong 30 ngày qua.</p></Card>;
  return <Daily rows={data.per_day} about="30 ngày qua" side={<span className="flex items-baseline gap-3">{data.simulated > 0 && <Origin of="simulated" />}<All href="/admin/jobs/">Xem job</All></span>} />;
}

/** Bốn việc ghi gần nhất trong nhật ký. `wide`: đứng một mình cả hàng nên chia hai cột. */
function Recent({ wide = false }: { wide?: boolean }) {
  const { data, error } = useGet<AuditData>("/admin/audit");
  return (
    <Card>
      <CardHead title="Việc vừa ghi" about={data ? `Nhật ký có ${int(data.total)} việc.` : undefined} side={<All href="/admin/audit/">Xem nhật ký</All>} />
      {error ? <Problem error={error} /> : !data ? <Loading className="h-72" /> : data.rows.length === 0 ? <p>Chưa có việc nào được ghi.</p> : (
        <Rows className={cn("divide-y-0 *:py-3", wide && "grid gap-x-8 gap-y-6 *:!py-0 @2xl/content:grid-cols-2")}>{data.rows.slice(0, 4).map((r) => (
          <li key={r.id} className="flex items-start gap-4">
            <Chip className="rounded-full text-sm font-medium uppercase">{initials(nameOf(data.names, r.actor))}</Chip>
            <div className="min-w-0 flex-1 leading-snug">
              <p className="text-sm font-medium [overflow-wrap:anywhere]">{nameOf(data.names, r.actor)}</p>
              <p className="note [overflow-wrap:anywhere]">{actionName(r.action)}: {nameOf(data.names, r.target)}</p>
              <p className="note num">{moment(r.at)}{r.simulated && <>, <Origin of="simulated" /></>}</p>
            </div>
          </li>
        ))}</Rows>)}
    </Card>
  );
}

const Row = ({ chart, audit }: { chart: React.ReactNode; audit: boolean }) => (chart || audit) && (
  <div className={cn("mt-4 grid items-start gap-4 *:min-w-0", chart && audit && "@min-[54rem]/content:grid-cols-[4fr_3fr]")}>{chart}{audit && <Recent wide={!chart} />}</div>
);

/** Lần so sánh drift gần nhất của đơn vị. Chưa so được cửa sổ nào thì bỏ hẳn biểu đồ để nhật ký dùng cả hàng; thẻ "Drift ảnh đầu vào" ở trên đã nói lý do. */
function OrgRow({ org, audit }: { org: string; audit: boolean }) {
  const { data, error } = useGet<DriftData>(`/orgs/${encodeURIComponent(org)}/drift`);
  const chart = data?.watched && data.windows.length ? <Ratios d={data} order={ranked(data)} newest={data.closed} page="/drift/" /> : !data && !error ? <Loading className="h-96" /> : null;
  return <Row chart={chart} audit={audit} />;
}

/** Hàng dưới của trang chính: một biểu đồ và các việc vừa ghi, tùy quyền của tài khoản. */
export function Panels({ me }: { me: Me }) {
  const may = (href: string) => allowed(PAGES.find((p) => p.href === href)!.needs, me.permissions), audit = may("/admin/audit/");
  if (may("/admin/jobs/")) return <Row chart={<Jobs30 />} audit={audit} />;
  return me.org_id && may("/drift/") ? <OrgRow org={me.org_id} audit={audit} /> : <Row chart={null} audit={audit} />;
}
