import { useEffect, useRef } from "react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { CircleHelp, Copy, Eye, Images, Shuffle, Tags } from "lucide-react";
import { cn } from "cn";
import { alarm, Card, CardHead, Grid, Stat } from "@/components/Card";
import { Loading, Notice, PageHead, Rop, Segments, Status } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Link } from "@/components/Link";
import { Pager } from "@/components/Pager";
import { Picture } from "@/components/Photo";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { choices, type Chosen, type Differ, FILTERS, type GroupsData, type ImagesData, loudFlags, readSearch, reasonText, type Shot, splitName, useList } from "@/lib/explore";
import { int } from "@/lib/format";
import { fullLabel, ropOf } from "@/lib/image";
import { PAGES } from "@/lib/pages";

const PAGE = PAGES.find((p) => p.href === "/explore/")!;

export default function Page() {
  return <Gate href="/explore/">{(me) => <Explore key={me.id} at={`/orgs/${encodeURIComponent(me.org_id!)}`} />}</Gate>;
}

function Explore({ at }: { at: string }) {
  const { chosen, page, groups } = readSearch(useSearch({ strict: false }) as Record<string, string>);
  const navigate = useNavigate();
  const go = (search: Record<string, string | undefined>) => navigate({ to: "/explore/", search, resetScroll: false });
  return (
    <>
      <PageHead title={PAGE.name} about={PAGE.about} side={
        <Segments aria-label="Xem gì">
          <Button variant="segment" size="segment" aria-pressed={!groups} onClick={() => groups && go(chosen)}>Mọi ảnh</Button>
          <Button variant="segment" size="segment" aria-pressed={groups} onClick={() => !groups && go({ ...chosen, view: "groups" })}>Nhóm gần trùng</Button>
        </Segments>
      } />
      {groups ? <Groups at={at} page={page} go={(p) => go({ ...chosen, view: "groups", p: p ? String(p + 1) : undefined })} />
        : <Shots at={at} chosen={chosen} page={page} go={(next, p = 0) => go({ ...next, p: p ? String(p + 1) : undefined })} />}
    </>
  );
}

/** Sang trang thì đưa đầu danh sách vào tầm nhìn, vì nút chuyển trang nằm ở cuối. */
function useTop() {
  const top = useRef<HTMLDivElement>(null);
  return { top, up: () => top.current?.scrollIntoView({ block: "start" }) };
}

const range = (page: number, size: number, shown: number, total: number, unit: string) => `${unit} ${int(page * size + 1)} đến ${int(page * size + shown)} trên ${int(total)}`;

function Shots({ at, chosen, page, go }: { at: string; chosen: Chosen; page: number; go: (chosen: Chosen, page?: number) => void }) {
  const path = `${at}/images?${new URLSearchParams({ ...chosen, page: String(page) })}`;
  const { data: d, error, old } = useList<ImagesData>(path);
  const { top, up } = useTop();
  const count = useRef<HTMLParagraphElement>(null), kept = useRef<ImagesData | null>(null), moved = useRef<string | null>(null);
  if (d) kept.current = d;
  const last = kept.current;          // đọc lỗi thì vẫn giữ hàng bộ lọc để chọn lại
  const pick = (next: Chosen) => { moved.current = path; go(next); };
  useEffect(() => {          // ô vừa dùng có thể biến mất cùng với lựa chọn của nó
    if (moved.current === null || moved.current === path || old || (!d && !error)) return;
    moved.current = null;
    if (document.activeElement === document.body) count.current?.focus();
  });
  const picked = Object.keys(chosen).length > 0;
  if (!last) return error ? <div className="space-y-4"><Problem error={error} />{(picked || page > 0) && <Button variant="outline" onClick={() => pick({})}>Bỏ mọi bộ lọc</Button>}</div> : <Loading className="h-96" />;
  const s = last.summary, end = d ? Math.max(0, Math.ceil(d.total / d.page_size) - 1) : 0;
  return (
    <div className="space-y-6">
      <Grid>
        <Stat tone={s.used ? "good" : "flow"} name="Ảnh đang dùng" icon={Images} value={int(s.used)} unit={s.excluded ? `${int(s.excluded)} ảnh khác đã loại` : "không ảnh nào bị loại"} />
        <Stat tone="flow" name="Chưa rõ có ROP hay không" icon={CircleHelp} value={int(s.unknown)} unit="trong các ảnh đang dùng" />
        <Stat tone="model" name="Nhóm gần trùng" icon={Copy} value={int(s.groups)} unit="máy tìm thấy trong đơn vị" />
      </Grid>
      <section aria-labelledby="shots" className="space-y-4">
        <h2 id="shots" className="sr-only">Ảnh khớp bộ lọc</h2>
        <div ref={top} className="flex scroll-mt-20 flex-wrap items-end gap-3">
          {FILTERS.map((f) => {
            const value = chosen[f.key], options = choices(f, last.facets[f.key], value ?? (f.all ? undefined : "ingested"), !d);
            if (options.length < 2 && !value) return null;          // không có gì để chọn
            return (
              <label key={f.key} className="grid max-w-full gap-1 text-sm font-medium">{f.name}
                <NativeSelect className="font-normal" value={value ?? (f.all ? "" : "ingested")} onChange={(e) => { const { [f.key]: _, ...rest } = chosen, v = e.target.value; pick(v && !(f.key === "status" && v === "ingested") ? { ...rest, [f.key]: v } : rest); }}>
                  {f.all && <option value="">{f.all}</option>}
                  {options.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
                </NativeSelect>
              </label>
            );
          })}
          {picked && <Button variant="outline" onClick={() => pick({})}>Bỏ mọi bộ lọc</Button>}
        </div>
        <p ref={count} tabIndex={-1} role="status" className="num w-fit">{old ? "Đang lọc…" : d ? `${int(d.total)} ảnh${picked ? " khớp bộ lọc" : ""}` : "Chưa đọc được danh sách"}</p>
        {!d ? (error ? <Problem error={error} /> : <Loading className="h-96" />) : d.rows.length === 0 ? <Notice>{d.total ? <>Trang này không có ảnh. <button type="button" className="link" onClick={() => pick(chosen)}>Về trang đầu</button></> : picked ? "Không có ảnh nào khớp với bộ lọc." : "Đơn vị này chưa có ảnh nào."}</Notice> : (
          <ul aria-busy={old} className={cn("grid grid-cols-2 gap-3 text-sm transition-opacity @2xl/content:grid-cols-4 @2xl/content:gap-4 @min-[62rem]/content:grid-cols-6", old && "opacity-60")}>
            {d.rows.map((x) => <li key={x.image_id}><Tile x={x} /></li>)}
          </ul>
        )}
        {d && end > 0 && d.rows.length > 0 && <Pager label="Ảnh khớp bộ lọc" page={Math.min(page, end)} last={end} go={(p) => { go(chosen, p); up(); }} text={range(d.page, d.page_size, d.rows.length, d.total, "Ảnh")} />}
      </section>
    </div>
  );
}

/** Mã ngắn cho trình đọc màn hình, vì nhiều ảnh có cùng nhãn, cùng tập và cùng máy chụp. */
const Name = ({ x }: { x: Shot }) => <span className="sr-only"> Ảnh {x.image_id.slice(0, 8)}</span>;

const Frame = ({ x }: { x: Shot }) => <span className="mb-3 block aspect-[4/3] w-full overflow-hidden rounded-md bg-photo"><Picture url={x.thumb} alt="" brief /></span>;

/** Một ảnh trong lưới. Ảnh đã loại không có trang chi tiết nên không bấm được. */
function Tile({ x }: { x: Shot }) {
  const notes = [...loudFlags(x.qc_flags), x.near > 0 && `gần như trùng ${int(x.near)} ảnh khác`, x.exact > 0 && `có ${int(x.exact)} bản sao y hệt`].filter(Boolean).join("; ");
  const inside = (
    <>
      <Frame x={x} />
      <Rop of="label" value={ropOf(x.label)}>{fullLabel(x.label)}</Rop>
      {x.status === "excluded" ? <span className="mt-1 block">Đã loại: {reasonText(x.exclude_reason)}</span> : <span className="mt-1 block">{splitName(x.split)}</span>}
      <span className="note block">{x.device ?? "Không ghi máy chụp"}</span>
      {notes && <span className="note block first-letter:uppercase">{notes}</span>}
      <Name x={x} />
    </>
  );
  const look = "block h-full rounded-lg border p-2 pb-3";
  return x.status === "excluded" ? <div className={look}>{inside}</div> : <Link href={`/image/?id=${x.image_id}`} className={cn(look, "transition-colors hover:border-input")}>{inside}</Link>;
}

const DIFFER: Record<Differ, string> = { label: "Khác nhãn", split: "Nằm ở hai tập khác nhau", eye: "Khác mắt", patient: "Khác mã bệnh nhân" };
const PARTS: Record<Differ, string> = { label: "nhãn", split: "tập chia", eye: "mắt", patient: "mã bệnh nhân" };

function Groups({ at, page, go }: { at: string; page: number; go: (page: number) => void }) {
  const { data: d, error, old } = useList<GroupsData>(`${at}/duplicates?page=${page}`);
  const { top, up } = useTop();
  if (error) return <Problem error={error} />;
  if (!d) return <Loading className="h-96" />;
  const last = Math.max(0, Math.ceil(d.total / d.page_size) - 1);
  /** Không nhóm nào có đủ dữ liệu để so thì không có con số, và không phải là ổn. */
  const check = (k: Differ, unit: string) => (d.compared[k] ? { tone: alarm(d.differ[k]), value: int(d.differ[k]), unit: `${unit}, trên ${int(d.compared[k])} nhóm so được` } : { tone: "flow" as const, value: "—", unit: d.total ? "chưa nhóm nào có đủ dữ liệu để so" : "chưa có nhóm nào để so" });
  return (
    <div className="space-y-6">
      <Grid>
        <Stat tone="model" name="Nhóm gần trùng" icon={Copy} value={int(d.total)} unit="máy tìm thấy trong đơn vị" />
        <Stat {...check("label", "nhóm có nhãn trái nhau")} name="Khác nhãn" icon={Tags} />
        <Stat {...check("split", "nhóm có ảnh ở hai tập")} name="Nằm ở hai tập" icon={Shuffle} />
        <Stat {...check("eye", "nhóm ghi cả mắt phải và trái")} name="Khác mắt" icon={Eye} />
      </Grid>
      <section aria-labelledby="groups" className="space-y-4">
        <div ref={top} className="scroll-mt-20">
          <h2 id="groups">Các nhóm ảnh gần như trùng</h2>
          <p className="note mt-1">Máy tìm bằng cách so hình và mạch máu, vẫn có thể nhầm. Nhóm có điều không khớp đứng trước. Chỉ so ảnh trong đơn vị của bạn, và chỉ so những gì đã biết.</p>
        </div>
        {d.groups.length === 0 ? <Notice>{d.total ? <>Trang này không có nhóm nào. <button type="button" className="link" onClick={() => go(0)}>Về trang đầu</button></> : "Không có nhóm ảnh gần như trùng nào trong đơn vị."}</Notice> : (
          <ul aria-busy={old} className={cn("grid items-start gap-4 transition-opacity *:min-w-0 @min-[54rem]/content:grid-cols-2", old && "opacity-60")}>
            {d.groups.map((g, i) => (
              <li key={g.images[0].image_id}><Card>
                <CardHead className="mb-4" title={`Nhóm ${int(d.page * d.page_size + i + 1)}`} side={
                  <div className="flex flex-wrap gap-x-4 gap-y-1">{g.differ.length ? g.differ.map((k) => <Status key={k} kind="warning">{DIFFER[k]}</Status>) : <Status kind={g.unknown.length ? "neutral" : "success"}>Không thấy điều gì trái nhau</Status>}</div>
                } />
                <ul className={cn("grid grid-cols-2 gap-4 text-sm", g.images.length > 2 && "@2xl/content:grid-cols-3")}>{g.images.map((x, n) => (
                  <li key={x.image_id} className="min-w-0">
                    <Frame x={x} />
                    <Rop of="label" value={ropOf(x.label)}>{fullLabel(x.label)}</Rop>
                    <span className="mt-1 block">{x.eye === "OD" ? "Mắt phải" : x.eye === "OS" ? "Mắt trái" : "Không ghi mắt"}</span>
                    <span className="block">{splitName(x.split)}</span>
                    <span className="note block">{x.device ?? "Không ghi máy chụp"}, <span className="num whitespace-nowrap">{x.width} × {x.height} px</span></span>
                    {x.status === "excluded" ? <span className="note block">Đã loại: {reasonText(x.exclude_reason)}</span>
                      : <Link href={`/image/?id=${x.image_id}`} className="link mt-1 inline-flex min-h-6 items-center">Mở ảnh<span className="sr-only"> {n + 1} của nhóm {int(d.page * d.page_size + i + 1)}</span></Link>}
                  </li>
                ))}</ul>
                {g.unknown.length > 0 && <p className="note mt-3">Thiếu dữ liệu nên chưa so được: {g.unknown.map((k) => PARTS[k]).join(", ")}.</p>}
              </Card></li>
            ))}
          </ul>
        )}
        {last > 0 && d.groups.length > 0 && <Pager label="Nhóm ảnh gần như trùng" page={Math.min(page, last)} last={last} go={(p) => { go(p); up(); }} text={range(d.page, d.page_size, d.groups.length, d.total, "Nhóm")} />}
      </section>
    </div>
  );
}
