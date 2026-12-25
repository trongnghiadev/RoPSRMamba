import { Boxes, Database, HardDrive, Inbox, Zap } from "lucide-react";
import { Fact, Notice, Status } from "@/components/Common";
import { type Column, DataTable } from "@/components/DataTable";
import { Card, CardHead, Grid, Rows, Stat, type Tone } from "@/components/Card";
import { Link } from "@/components/Link";
import { modelParts, type Part, PART_STATES, type SystemData } from "@/lib/admin";
import { dec, int, moment, size } from "@/lib/format";
import { Board } from "./Board";

const ICONS: Record<string, typeof Database> = { mongo: Database, redis: Zap, queue: Inbox, storage: HardDrive, model: Boxes };
const NAMES: Record<string, string> = { mongo: "MongoDB", redis: "Redis", queue: "Hàng đợi", storage: "Kho tệp", model: "Mô hình đang dùng" };

const THEMES: Record<string, Tone> = { queue: "flow", model: "model" };

/** Phần đang hỏng thì báo động; phần chưa bật và hàng đợi trống thì để trắng; còn lại theo chủ đề. */
const tone = (p: Part): Tone | false => p.state === "down" ? "alert" : p.state !== "off" && !(p.id === "queue" && !p.waiting && !p.running) && (THEMES[p.id] ?? "resource");

/** [câu trả lời, giải thích] của một phần. */
function look(p: Part): [string, string] {
  if (p.state === "down") return ["—", p.id === "redis" ? "API vẫn chạy nhưng chậm hơn, không giới hạn số lần gọi và mất số trực tiếp." : "Không đọc được số tin đang chờ."];
  if (p.state === "off") return ["—", { redis: "Không có cache, số trực tiếp và giới hạn số lần gọi.", queue: "API không nhận yêu cầu dự đoán.", storage: "Không gửi hay xem ảnh được.", model: "Chưa mô hình nào được kích hoạt." }[p.id] ?? ""];
  switch (p.id) {
    case "mongo": return [`${dec(p.ms!)} ms`, `để trả lời một lệnh. Bản ${p.version}, dùng ${size(p.bytes!)} trên đĩa.`];
    case "redis": return [`${dec(p.ms!)} ms`, `để trả lời một lệnh. Bản ${p.version ?? "không rõ"}, ${int(p.keys!)} khóa, ${size(p.bytes!)} bộ nhớ.`];
    case "queue": return [int(p.waiting!), `tin đang chờ, ${int(p.running!)} tin đang chạy, ${p.dead === null ? "không đọc được số tin hỏng" : `${int(p.dead!)} tin hỏng`}. ${p.kind === "sqs" ? "Số của SQS, chỉ gần đúng." : "Hàng đợi trong bộ nhớ của API trên máy."}`];
    case "storage": return p.kind === "s3" ? ["S3", "API ký đường dẫn tạm; trang này chưa thử đọc hay ghi."] : ["Trên máy", "Ảnh lấy từ ổ đĩa thay cho S3; trang này chưa thử đọc hay ghi."];
    default: return [modelParts(p.name!).name, p.state === "limited" ? `Bản ${modelParts(p.name!).version} là giả lập nên không chạy dự đoán mới được.` : `Bản ${modelParts(p.name!).version}, chạy dự đoán được.`];
  }
}

type Row = SystemData["collections"][number];
const COLUMNS: Column<Row>[] = [
  { id: "name", header: "Bảng", accessorFn: (c) => c.name, meta: { className: "font-medium" } },
  { id: "docs", header: "Số dòng", accessorFn: (c) => c.docs, cell: ({ getValue }) => int(getValue()), meta: { num: true } },
  { id: "stored", header: "Dữ liệu", accessorFn: (c) => c.stored, cell: ({ getValue }) => size(getValue()), meta: { num: true, className: "whitespace-nowrap" } },
  { id: "indexes", header: "Chỉ mục", accessorFn: (c) => c.indexes, cell: ({ getValue }) => size(getValue()), meta: { num: true, className: "whitespace-nowrap" } },
];

export default function System() {
  return (
    <Board<SystemData> href="/admin/system/" path="/admin/system" every={30}>{(d) => (
      <>
        <Grid className="@min-[54rem]/content:grid-cols-6 @min-[54rem]/content:*:col-span-2 @min-[54rem]/content:*:nth-[n+4]:col-span-3">{d.parts.map((p) => {
          const [value, unit] = look(p), state = PART_STATES[p.state];
          return <Stat key={p.id} tone={tone(p)} name={NAMES[p.id] ?? p.id} icon={ICONS[p.id] ?? Database} value={value} unit={unit}><Status kind={state.kind}>{state.text}</Status></Stat>;
        })}</Grid>
        <div className="grid items-start gap-4 *:min-w-0 @min-[54rem]/content:grid-cols-[3fr_2fr]">
          <Card>
            <CardHead title="Dung lượng MongoDB theo bảng" about="Dữ liệu và chỉ mục trên đĩa của từng bảng." />
            <DataTable label="Dung lượng từng bảng của MongoDB" data={d.collections} rowId={(c) => c.name} columns={COLUMNS} page={10} />
          </Card>
          <div className="space-y-4">
            <Card>
              <CardHead title="API" />
              <dl className="grid gap-4 @xl/content:grid-cols-2 @min-[54rem]/content:grid-cols-1">
                <Fact name="Chạy từ lúc">{moment(d.started)}</Fact>
                <Fact name="Giới hạn số lần gọi">{int(d.rate_limit)} lần mỗi phút cho từng loại yêu cầu</Fact>
                <Fact name="Lỗi khi gọi Redis từ lúc chạy">{int(d.cache_errors)}</Fact>
              </dl>
            </Card>
            <Card>
              <CardHead title="Khóa đang giữ" about="Khóa ngăn hai tiến trình cùng làm một việc, ví dụ cùng kích hoạt mô hình." />
              {d.locks === null ? <p>Không đọc được vì Redis không trả lời.</p> : d.locks.length === 0 ? <p>Không việc nào đang giữ khóa.</p>
                : <Rows>{d.locks.map((l) => <li key={l.name}><span className="font-medium [overflow-wrap:anywhere]">{l.name}</span><span className="note block">tự nhả sau {int(l.ttl_s)} giây</span></li>)}</Rows>}
            </Card>
          </div>
        </div>
        <Notice>Trang này chỉ đo những phần API đang nối tới. Lambda, Glue và chi phí AWS chưa có ở đây; xem trên AWS Console. Lịch sử mô hình ở trang <Link href="/admin/models/" className="link">Mô hình</Link>.</Notice>
      </>
    )}</Board>
  );
}
