import { useEffect, useRef, useState } from "react";
import { ImagePlus, X } from "lucide-react";
import { cn } from "cn";
import { Notice } from "@/components/Common";
import { Card, Chip } from "@/components/Glass";
import { Problem } from "@/components/Gate";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { fileUrl, request } from "@/lib/api";
import { useGet } from "@/lib/image";
import { check, type Link, MAX_FILES, megabytes, sendAll } from "@/lib/upload";

type Row = { key: number; file: File; type?: string; sha256?: string; preview?: string; eye: "" | "OD" | "OS"; problem?: string; phase: "checking" | "ready" | "sending" | "failed" };
type Case = { _id: string; case_code: string };

/** `onNamed`: báo tên tệp trên máy ứng với mã tải lên, để bảng bên dưới hiện được tên mà không phải gửi tên đi. */
export function UploadForm({ org, cases, onSending, onNamed, onFailed }: { org: string; cases: boolean; onSending: (on: boolean) => void; onNamed: (uploadId: string, name: string) => void; onFailed: (uploadId: string) => void }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [caseId, setCaseId] = useState("");
  const [looked, setLooked] = useState(false);
  const [sending, setSending] = useState<{ done: number; all: number } | null>(null);
  const [note, setNote] = useState<React.ReactNode>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const last = useRef(0);
  const stop = useRef(new AbortController());
  const previews = useRef(new Set<string>());
  const listed = useRef(new Set<number>());                        // khóa các dòng đang có; đọc được ngay cả khi React chưa vẽ lại

  useEffect(() => {
    const urls = previews.current, s = (stop.current = new AbortController());
    return () => { s.abort(); urls.forEach((u) => URL.revokeObjectURL(u)); urls.clear(); };
  }, []);

  useEffect(() => {
    onSending(!!sending);
    if (!sending) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [!!sending]);          // eslint-disable-line react-hooks/exhaustive-deps

  const patch = (key: number, p: Partial<Row>) => setRows((r) => r.map((x) => (x.key === key ? { ...x, ...p } : x)));
  const forget = (x?: Row) => { if (x?.preview) { URL.revokeObjectURL(x.preview); previews.current.delete(x.preview); } };
  const drop = (key: number) => { listed.current.delete(key); forget(rows.find((x) => x.key === key)); setRows((r) => r.filter((x) => x.key !== key)); };

  async function add(files: File[]) {
    const { signal } = stop.current;
    const room = Math.max(0, MAX_FILES - listed.current.size), taken = files.slice(0, room);
    setNote(files.length > room ? <Notice kind="warning">Mỗi lần chọn được tối đa {MAX_FILES} ảnh, nên {files.length - room} tệp cuối chưa được thêm.</Notice> : null);
    if (!taken.length) return;
    setLooked(false);
    const fresh = taken.map((file): Row => ({ key: ++last.current, file, eye: "", phase: "checking" }));
    fresh.forEach((x) => listed.current.add(x.key));
    setRows((r) => [...r, ...fresh]);
    for (const x of fresh) {                                       // lần lượt, để không giữ nhiều ảnh lớn trong bộ nhớ cùng lúc
      if (!listed.current.has(x.key)) continue;
      const got = await check(x.file);
      if (signal.aborted) return;
      if (!listed.current.has(x.key)) continue;                    // đã bỏ trong lúc kiểm tra
      if ("problem" in got) { patch(x.key, { problem: got.problem, phase: "ready" }); continue; }
      let preview: string | undefined;
      if (got.type !== "image/tiff") previews.current.add((preview = URL.createObjectURL(new Blob([x.file], { type: got.type }))));
      patch(x.key, { ...got, preview, phase: "ready" });
    }
  }

  const first = new Map<string, number>();                         // ảnh trùng: chỉ gửi bản đứng trước
  rows.forEach((x) => { if (x.sha256 && !first.has(x.sha256)) first.set(x.sha256, x.key); });
  const problem = (x: Row) => x.problem ?? (x.sha256 && first.get(x.sha256) !== x.key ? "Trùng với một ảnh khác trong danh sách." : undefined);
  const good = rows.filter((x) => x.sha256 && !problem(x)), checking = rows.some((x) => x.phase === "checking");
  const why = checking ? "Đang kiểm tra tệp." : !good.length ? "Chưa có ảnh nào gửi được." : !looked ? "Đánh dấu vào ô xác nhận ở trên trước khi gửi." : null;

  async function send() {
    const { signal } = stop.current;
    let done = 0, failed = 0;
    setNote(null);
    setSending({ done, all: good.length });
    setRows((r) => r.map((x) => (x.phase === "failed" ? { ...x, phase: "ready" } : x)));
    try {
      await sendAll(good, async (part) => {
        const r = await request<{ uploads: Link[] }>("/uploads", { method: "POST", signal, headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ case_id: caseId || null, files: part.map((x) => ({ sha256: x.sha256, bytes: x.file.size, content_type: x.type, eye: x.eye || null })) }) });
        r.uploads.forEach((u, i) => onNamed(u.upload_id, part[i].file.name));
        return r.uploads;
      }, async (x, link) => {
        patch(x.key, { phase: "sending" });
        const ok = await fetch(fileUrl(link.url), { method: "PUT", headers: link.headers, body: x.file, signal }).then((r) => r.ok, () => false);
        if (signal.aborted) return;
        if (!ok) { failed++; onFailed(link.upload_id); return patch(x.key, { phase: "failed" }); }
        listed.current.delete(x.key);
        forget(x);
        setRows((r) => r.filter((y) => y.key !== x.key));
        setSending({ done: ++done, all: good.length });
      }, signal);
      if (failed) setNote(<Notice kind="error">{failed} ảnh gửi không thành công và còn trong danh sách. Kiểm tra mạng rồi gửi lại.</Notice>);
      else {
        setCaseId("");                                             // ảnh gửi lần sau thường của bệnh nhân khác
        setNote(<Notice kind="success">Đã gửi {done} ảnh. Theo dõi ở bảng bên dưới.</Notice>);
      }
    } catch (e) {
      if (!signal.aborted) setNote(<><Problem error={e} />{done > 0 && <p className="mt-2">Đã gửi được {done} ảnh, các ảnh còn lại vẫn trong danh sách.</p>}</>);
    } finally {
      if (!signal.aborted) setSending(null);
    }
  }

  return (
    <Card flat aria-labelledby="pick" className="space-y-5">
      <h2 id="pick">Chọn ảnh</h2>
      <div className={cn("grid items-start gap-5", cases && "@min-[54rem]/content:grid-cols-[28fr_72fr] @min-[54rem]/content:gap-8")}>
      {cases && <PickCase org={org} value={caseId} onChange={setCaseId} disabled={!!sending} />}
      <div className={cn("inset flex min-w-0 flex-col items-center gap-3 rounded-xl border border-dashed border-input p-6 text-center transition-colors duration-200 @2xl/content:py-10", over && "border-solid border-link !bg-accent")}
        onDragOver={(e) => { e.preventDefault(); setOver(!sending); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!sending) add([...e.dataTransfer.files]); }}>
        <input ref={input} type="file" multiple accept=".jpg,.jpeg,.png,.tif,.tiff" className="hidden" aria-label="Tệp ảnh" tabIndex={-1}
          onChange={(e) => { const f = [...(e.target.files ?? [])]; e.target.value = ""; add(f); }} />
        <Chip className={cn("size-14 transition-transform duration-200 [&_svg]:size-6", over && "scale-110")}><ImagePlus /></Chip>
        <Button variant={rows.length ? "outline" : "default"} disabled={!!sending} onClick={() => input.current?.click()}>{rows.length ? "Thêm ảnh" : "Chọn ảnh"}</Button>
        <p className="note">{over ? "Thả ra để thêm ảnh." : "hoặc kéo thả vào đây."} JPG, PNG, TIFF; tối đa 25 MB mỗi ảnh, {MAX_FILES} ảnh mỗi lần.</p>
      </div>
      </div>
      {rows.length > 0 && (
        <>
          <Table label="Ảnh sắp gửi">
            <TableHeader><tr><TableHead>Ảnh</TableHead><TableHead>Tệp trên máy</TableHead><TableHead>Mắt</TableHead><TableHead>Kiểm tra</TableHead><TableHead><span className="sr-only">Bỏ khỏi danh sách</span></TableHead></tr></TableHeader>
            <TableBody>{rows.map((x) => (
              <TableRow key={x.key}>
                <TableCell>{x.preview
                  ? <a href={x.preview} target="_blank" rel="noreferrer" aria-label={`Mở lớn ${x.file.name}`} className="block h-28 w-36 overflow-hidden rounded-lg bg-photo">
                      <img src={x.preview} alt="" className="size-full object-contain" /></a>
                  : <span className="note block w-36">{x.type === "image/tiff" ? "Trình duyệt không xem trước được TIFF. Hãy mở ảnh bằng phần mềm khác để kiểm tra." : "Không có bản xem"}</span>}</TableCell>
                <TableCell className="min-w-40 [overflow-wrap:anywhere]">{x.file.name}<span className="note num block">{megabytes(x.file.size)}</span></TableCell>
                <TableCell><NativeSelect className="min-w-32" aria-label={`Mắt trong ảnh ${x.file.name}`} value={x.eye} disabled={!!sending || !!problem(x)} onChange={(e) => patch(x.key, { eye: e.target.value as Row["eye"] })}>
                  <option value="">Không ghi</option><option value="OD">Phải</option><option value="OS">Trái</option></NativeSelect></TableCell>
                <TableCell className="min-w-40">{problem(x) ? <span className="text-error">{problem(x)} Ảnh này sẽ không được gửi.</span>
                  : x.phase === "checking" ? "Đang kiểm tra…" : x.phase === "sending" ? "Đang gửi…" : x.phase === "failed" ? <span className="text-error">Gửi không thành công.</span> : "Gửi được"}</TableCell>
                <TableCell className="text-right"><Button variant="ghost" size="icon" disabled={!!sending} aria-label={`Bỏ ${x.file.name}`} onClick={() => drop(x.key)}><X aria-hidden="true" /></Button></TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
          <div className="space-y-3">
            <p>Nhiều máy chụp in tên hoặc mã hồ sơ ngay trên ảnh. Hệ thống không xóa được phần chữ đó. Hãy mở từng ảnh để kiểm tra, và cắt bỏ chữ trước khi gửi.</p>
            <label className="flex max-w-[70ch] items-start gap-3 font-medium"><input type="checkbox" className="mt-1 size-5 shrink-0 accent-primary" checked={looked} disabled={!!sending || checking} onChange={(e) => setLooked(e.target.checked)} />
              Tôi đã xem từng ảnh và không thấy tên, ngày sinh hay mã hồ sơ của bệnh nhân.</label>
            <p className="note">Tên tệp chỉ hiện trên máy này, không gửi lên. Thông tin ẩn trong tệp, như ngày chụp, bị xóa ở bản dùng để xem và dự đoán; tệp gốc được lưu nguyên vẹn, không ai xem được từ trang web.</p>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Button disabled={!!why || !!sending} aria-describedby={why ? "send-why" : undefined} onClick={send}>{sending ? "Đang gửi…" : `Gửi ${good.length} ảnh`}</Button>
            {why && !sending && <span id="send-why" className="note">{why}</span>}
          </div>
        </>
      )}
      <div aria-live="polite" className={cn(!sending && "!mt-0")}>{sending && <p>Đã gửi {sending.done} trên {sending.all} ảnh. Giữ trang này mở tới khi gửi xong và ảnh có dự đoán.</p>}</div>
      {note}
    </Card>
  );
}

function PickCase({ org, value, onChange, disabled }: { org: string; value: string; onChange: (id: string) => void; disabled: boolean }) {
  const { data, error } = useGet<Case[]>(`/orgs/${encodeURIComponent(org)}/cases`);
  return (
    <div className="space-y-2">
      <label className="block text-sm font-medium" htmlFor="case">Ca khám (không bắt buộc)</label>
      <NativeSelect id="case" aria-describedby="case-note" value={value} disabled={disabled || !data} onChange={(e) => onChange(e.target.value)}>
        <option value="">Chưa gán ca</option>{data?.map((c) => <option key={c._id} value={c._id}>{c.case_code}</option>)}
      </NativeSelect>
      <p id="case-note" className="note">Áp dụng cho mọi ảnh trong lần gửi này. Danh sách chỉ gồm 20 ca gần nhất. Ảnh chưa gán ca không hiện trong dòng thời gian bệnh nhân.</p>
      {error ? <Problem error={error} /> : null}
    </div>
  );
}
