import { cn } from "cn";
import { Database, GitCommitVertical, Hourglass, Images } from "lucide-react";
import { Fact, Notice, Status } from "@/components/Common";
import { Card, CardHead, Grid, Rows, Stat } from "@/components/Card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type DataData, since } from "@/lib/admin";
import { int, moment, seconds, size } from "@/lib/format";
import { Board } from "./Board";

const PARTS: [string, string][] = [["train", "Huấn luyện"], ["val", "Kiểm định"], ["test", "Kiểm tra"], ["test_external", "Kiểm tra ngoài"]];
const BENCH: Record<string, string> = { E3: "Cùng một việc, bốn công cụ xử lý", E10: "Truy vấn MongoDB: lọc ở đâu thì nhanh", E19: "Có và không có pipeline" };
const CONFIGS: Record<string, string> = { A_khong_pipeline: "đọc thẳng tệp gốc", B_pipeline: "qua pipeline", parquet: "đọc bản Parquet", pushdown: "lọc trong MongoDB", spark_filter: "lọc trong Spark" };
/** Câu truy vấn của một cách chạy; các câu khác nhau làm việc khác nhau nên không so với nhau. */
const query = (c: string) => (c.includes(":") ? c.split(":")[0] : "");
const config = (c: string) => { const [q, way] = c.split(":"); return way ? `${q.toUpperCase()}, ${CONFIGS[way] ?? way}` : (CONFIGS[c] ?? c); };

export default function Data() {
  return (
    <Board<DataData> href="/admin/data/" path="/admin/data">{(d) => {
      const [now, ...older] = d.versions, sets = [...new Set(d.bench.map((b) => b.experiment))];
      const used = d.sources.reduce((n, s) => n + (s.by_status.ingested ?? 0), 0), out = d.sources.reduce((n, s) => n + (s.by_status.excluded ?? 0), 0), late = d.sync.filter((s) => s.watermark === null).length;
      return (
        <>
          <Grid>
            <Stat tone={used ? "good" : "flow"} name="Ảnh đang dùng" icon={Images} value={int(used)} unit={`${int(out)} ảnh khác bị loại`} />
            <Stat tone="people" name="Nguồn dữ liệu" icon={Database} value={int(d.sources.length)} unit={d.sources.some((s) => s.source === "upload") ? "gồm bộ dữ liệu công khai và ảnh tải lên" : "đều là bộ dữ liệu công khai"} />
            <Stat tone="people" name="Phiên bản dữ liệu" icon={GitCommitVertical} value={int(d.version_count)} unit={now ? `mới nhất tạo lúc ${moment(now.created)}` : "chưa tạo phiên bản nào"} />
            <Stat tone="flow" name="Bảng chờ đồng bộ" icon={Hourglass} value={d.sync.length ? int(late) : "—"} unit={d.sync.length ? `trên ${int(d.sync.length)} bảng chưa sang kho phân tích lần nào` : "chưa có thông tin đồng bộ"} />
          </Grid>
          <Card>
            <CardHead title="Ảnh theo nguồn" />
            <Table label="Ảnh theo nguồn">
              <TableHeader><tr><TableHead>Nguồn</TableHead><TableHead num>Đang dùng</TableHead><TableHead num>Bị loại</TableHead><TableHead num>Theo hồ sơ bộ dữ liệu</TableHead><TableHead>Nhận gần nhất</TableHead><TableHead>Giấy phép</TableHead></tr></TableHeader>
              <TableBody>{d.sources.map((s) => (
                <TableRow key={s.source}>
                  <TableCell className="min-w-44"><span className="font-medium">{s.source === "upload" ? "Tải lên từ trang web" : s.source}</span>{s.title && <span className="note block">{s.title}</span>}</TableCell>
                  <TableCell num>{int(s.by_status.ingested ?? 0)}</TableCell><TableCell num>{int(s.by_status.excluded ?? 0)}</TableCell>
                  <TableCell num>{s.declared === null ? "—" : int(s.declared)}</TableCell><TableCell className="num whitespace-nowrap">{since(s.last)}</TableCell><TableCell className="min-w-40">{s.license ?? "—"}</TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
          </Card>
          {d.duplicates.length > 0 && (
            <Card>
              <CardHead title="Ảnh gần như trùng" about="Máy tìm bằng cách so hình và mạch máu, vẫn có thể nhầm. Nhóm có ảnh từ hai nguồn nghĩa là một bệnh nhân có thể nằm ở cả hai bộ dữ liệu, nên cả nhóm phải nằm cùng một phía khi chia tập." />
              <Table label="Ảnh gần như trùng theo nguồn">
                <TableHeader><tr><TableHead>Nguồn của các ảnh trong nhóm</TableHead><TableHead num>Số nhóm</TableHead><TableHead num>Số ảnh</TableHead><TableHead num>Nhóm khác nhãn</TableHead></tr></TableHeader>
                <TableBody>{d.duplicates.map((x) => <TableRow key={x.sources.join()}><TableCell className="font-medium">{x.sources.length > 1 ? x.sources.join(" và ") : `Chỉ trong ${x.sources[0]}`}</TableCell><TableCell num>{int(x.groups)}</TableCell><TableCell num>{int(x.images)}</TableCell><TableCell num>{x.conflicts === null ? "—" : int(x.conflicts)}</TableCell></TableRow>)}</TableBody>
              </Table>
            </Card>
          )}
          <div className="grid items-start gap-4 *:min-w-0 @min-[54rem]/content:grid-cols-2">
            <Card className="space-y-4">
              <h2>Phiên bản dữ liệu mới nhất</h2>
              {!now ? <p>Chưa có phiên bản dữ liệu nào.</p> : <>
                <div><p className="value text-2xl">{now.id}</p><p className="note mt-1.5">Tạo lúc {moment(now.created)}</p></div>
                <dl className="grid grid-cols-2 gap-4">{PARTS.map(([k, name]) => <Fact key={k} name={name}><span className="num">{now.counts[k] === undefined ? "—" : `${int(now.counts[k])} ảnh`}</span></Fact>)}</dl>
                <p className="note">Tiền xử lý {now.preprocess ?? "không rõ"}, cách chia {now.split ?? "không rõ"}, kiểm tra ngoài bằng {now.external ?? "không rõ"}, mã nguồn <code>{now.commit?.slice(0, 7) ?? "không rõ"}</code>.</p>
                {older.length > 0 && <details><summary className="link text-sm">{int(older.length)} phiên bản trước</summary><Rows className="mt-4">{older.map((v) => <li key={v.id}><span className="font-medium">{v.id}</span><span className="note block">{moment(v.created)}, {v.checksum && v.checksum === now.checksum ? "cùng nội dung với bản mới nhất" : "nội dung khác bản mới nhất"}</span></li>)}</Rows></details>}
              </>}
            </Card>
            <Card className="space-y-4">
              <h2>Đồng bộ sang kho phân tích</h2>
              <Table label="Đồng bộ từ MongoDB sang kho phân tích">
                <TableHeader><tr><TableHead>Bảng</TableHead><TableHead>Đồng bộ tới</TableHead><TableHead num>Dòng đọc lần cuối</TableHead></tr></TableHeader>
                <TableBody>{d.sync.map((s) => <TableRow key={s.collection}><TableCell className="font-medium">{s.collection}</TableCell><TableCell className="num">{s.watermark === null ? <Status kind="waiting">Chưa đồng bộ</Status> : moment(s.watermark)}</TableCell><TableCell num>{s.read === null ? "—" : int(s.read)}</TableCell></TableRow>)}</TableBody>
              </Table>
              <Notice>Lịch sử từng lần chạy của pipeline nằm ở bảng <code>ops.pipeline_runs</code> trong kho phân tích. API chưa đọc được bảng đó nên trang này chưa hiện.</Notice>
            </Card>
          </div>
          {sets.length > 0 && (
            <Card>
              <CardHead title="Các lần đo tốc độ" about="Đo trên máy phát triển, không phải lần chạy phục vụ người dùng. Thanh dài là chậm, chỉ so trong cùng một nhóm và cùng một câu truy vấn. Đỏ là cho kết quả sai, xanh lục là đã đối chiếu và đúng hết. Nhóm chưa đối chiếu thì xanh biển là cách nhanh nhất, xám là các cách còn lại." />
              <div className="grid gap-x-10 gap-y-8 *:min-w-0 @min-[54rem]/content:grid-cols-2">
                {sets.flatMap((e) => [...new Set(d.bench.filter((b) => b.experiment === e).map((b) => b.scale))].map((scale) => {
                  const rows = d.bench.filter((b) => b.experiment === e && b.scale === scale).sort((a, b) => query(a.config).localeCompare(query(b.config)) || a.median_s - b.median_s), top = Math.max(...rows.map((b) => b.median_s));
                  /** Nhanh nhất trong các cách không sai của cùng một câu truy vấn. Chỉ còn một cách thì không có gì để so. */
                  const best = (b: (typeof rows)[number]) => { const right = rows.filter((x) => query(x.config) === query(b.config) && !x.wrong); return !b.wrong && right.length > 1 && right.every((x) => b.median_s <= x.median_s); };
                  return (
                    <section key={e + scale} aria-label={`${BENCH[e] ?? e}, dữ liệu ${scale}`}>
                      <h3>{BENCH[e] ?? e}</h3>
                      <p className="note">Thí nghiệm {e}, dữ liệu {scale.replace("x", " lần")}</p>
                      <ul className="mt-3 space-y-3">{rows.map((b, i) => (
                        <li key={b.config}>
                          <p className="flex flex-wrap items-baseline justify-between gap-x-4 text-sm"><span className="font-medium">{config(b.config)}</span><span>{best(b) && "nhanh nhất, "}<b className="num">{seconds(b.median_s)}</b><span className="text-muted-foreground"> · {int(b.runs)} lần{b.rss_mb ? ` · ${size(b.rss_mb * 1024 ** 2)}` : ""}</span></span></p>
                          {b.wrong !== null && <p className="text-sm">{b.wrong ? `Sai ${int(b.wrong)} con số so với đáp án chuẩn` : "Đúng hết so với đáp án chuẩn"}</p>}
                          <div aria-hidden="true" className="mt-1.5 h-2 rounded-full bg-muted"><div className={cn("grow-x h-full rounded-full", b.wrong ? "bg-warning" : b.wrong === 0 ? "bg-success" : best(b) ? "bg-chart-1" : "bg-input")} style={{ width: `${(b.median_s / top) * 100}%`, "--turn": 3 + i } as React.CSSProperties} /></div>
                        </li>
                      ))}</ul>
                    </section>
                  );
                }))}
              </div>
              <p className="note mt-6">Mỗi dòng ghi thời gian mức giữa, số lần đo và bộ nhớ cao nhất của đợt đo mới nhất. Bộ nhớ giữa các cách chạy Spark không so với nhau được, vì JVM giữ lại phần đã dùng.</p>
            </Card>
          )}
        </>
      );
    }}</Board>
  );
}
