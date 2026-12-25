import { Boxes, Database, HardDrive, Inbox, Zap } from "lucide-react";
import { Fact, Notice, Status } from "@/components/Common";
import { type Column, DataTable } from "@/components/DataTable";
import { Card, Chip } from "@/components/Glass";
import { Link } from "@/components/Link";
import { modelParts, type Part, PART_STATES, type SystemData } from "@/lib/admin";
import { dec, int, moment, size } from "@/lib/format";
import { Board, Stat } from "./Board";

const ICONS: Record<string, typeof Database> = { mongo: Database, redis: Zap, queue: Inbox, storage: HardDrive, model: Boxes };
const NAMES: Record<string, string> = { mongo: "MongoDB", redis: "Redis", queue: "Hàng đợi", storage: "Kho tệp", model: "Mô hình đang dùng" };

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
        <ul className="flex flex-wrap gap-4 *:min-w-0 *:flex-[1_1_17rem]">
          {d.parts.map((p, i) => {
            const Icon = ICONS[p.id] ?? Database, [value, unit] = look(p), state = PART_STATES[p.state];
            return <li key={p.id} className="flex"><Stat turn={i} name={NAMES[p.id] ?? p.id} icon={<Chip><Icon /></Chip>} value={value} unit={unit}><Status kind={state.kind}>{state.text}</Status></Stat></li>;
          })}
        </ul>
        <div className="grid items-start gap-4 *:min-w-0 @min-[54rem]/content:grid-cols-[3fr_2fr]">
          <Card flat turn={5} className="space-y-4">
            <h2>Dung lượng MongoDB theo bảng</h2>
            <DataTable label="Dung lượng từng bảng của MongoDB" data={d.collections} rowId={(c) => c.name} columns={COLUMNS} page={10} />
          </Card>
          <div className="space-y-4">
            <Card flat turn={6} className="space-y-4">
              <h2>API</h2>
              <dl className="grid gap-3 @xl/content:grid-cols-2 @min-[54rem]/content:grid-cols-1">
                <Fact name="Chạy từ lúc">{moment(d.started)}</Fact>
                <Fact name="Giới hạn số lần gọi">{int(d.rate_limit)} lần mỗi phút cho từng loại yêu cầu</Fact>
                <Fact name="Lỗi khi gọi Redis từ lúc chạy">{int(d.cache_errors)}</Fact>
              </dl>
            </Card>
            <Card flat turn={7} className="space-y-3">
              <h2>Khóa đang giữ</h2>
              {d.locks === null ? <p>Không đọc được vì Redis không trả lời.</p> : d.locks.length === 0 ? <p>Không việc nào đang giữ khóa.</p>
                : <ul className="space-y-2">{d.locks.map((l) => <li key={l.name} className="inset rounded-lg px-4 py-2.5"><span className="font-medium [overflow-wrap:anywhere]">{l.name}</span><span className="note block">tự nhả sau {int(l.ttl_s)} giây</span></li>)}</ul>}
              <p className="note">Khóa ngăn hai tiến trình cùng làm một việc, ví dụ cùng kích hoạt mô hình.</p>
            </Card>
          </div>
        </div>
        <Notice>Trang này chỉ đo những phần API đang nối tới. Lambda, Glue và chi phí AWS chưa có ở đây; xem trên AWS Console. Lịch sử mô hình ở trang <Link href="/admin/models/" className="link">Mô hình</Link>.</Notice>
      </>
    )}</Board>
  );
}
