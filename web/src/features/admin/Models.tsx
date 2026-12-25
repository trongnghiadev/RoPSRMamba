import { Confirm } from "@/components/Confirm";
import { Notice, Origin, Status } from "@/components/Common";
import { Card } from "@/components/Glass";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type Model, MODEL_STATES, modelParts, type ModelsData } from "@/lib/admin";
import { send } from "@/lib/api";
import { day, int } from "@/lib/format";
import { Board } from "./Board";

const auc3 = (v: number) => v.toLocaleString("vi-VN", { minimumFractionDigits: 3, maximumFractionDigits: 3 });

function Auc({ m }: { m: Model }) {
  const { auc_val, auc_val_ci95: ci, n_val, auc_ensemble, n_eval } = m.metrics, auc = auc_val ?? auc_ensemble, n = auc_val === undefined ? n_eval : n_val;
  if (auc === undefined) return <>chưa đo</>;
  return <><b className="num">{auc3(auc)}</b>{m.simulated && <>{" "}<Origin of="simulated" /></>}<span className="note block">{ci ? `khoảng tin cậy 95%: ${auc3(ci[0])} đến ${auc3(ci[1])}` : "không có khoảng tin cậy"}{n ? `, ${int(n)} ảnh` : ""}</span></>;
}

export default function Models() {
  return (
    <Board<ModelsData> href="/admin/models/" path="/admin/models">{(d, reload, me) => {
      const active = d.models.find((m) => m._id === d.active), can = me.permissions.includes("MODEL_ACTIVATE");
      return (
        <>
          <Card flat turn={0} className="space-y-3">
            <h2>Đang dùng</h2>
            {!active ? <p>Chưa mô hình nào được kích hoạt nên hệ thống chưa dự đoán được.</p> : <>
              <p className="value text-[1.75rem] [overflow-wrap:anywhere]">{modelParts(active._id).name}</p>
              <p className="note">Phiên bản {modelParts(active._id).version}, huấn luyện trên {active.data_version}. {active.uploaded_by ?? "Không rõ ai"} tải lên, {active.activated_by ?? "không rõ ai"} kích hoạt.</p>
              {active.simulated && <Notice kind="warning">Đây là bản giả lập: dự đoán hiện có do dữ liệu mẫu tạo ra và ảnh mới không được dự đoán. Kích hoạt một mô hình thật bên dưới để dự đoán ảnh mới.</Notice>}
            </>}
          </Card>
          <Card flat turn={1} className="space-y-4">
            <h2>Các mô hình đã đăng ký</h2>
            <Table label="Các mô hình đã đăng ký">
              <TableHeader><tr><TableHead>Mô hình</TableHead><TableHead>Trạng thái</TableHead><TableHead>AUC trên tập kiểm định</TableHead><TableHead>Huấn luyện trên</TableHead><TableHead><span className="sr-only">Thao tác</span></TableHead></tr></TableHeader>
              <TableBody>{d.models.map((m) => {
                const { name, version } = modelParts(m._id), s = MODEL_STATES[m.status], mine = m.uploaded_by === me.id;
                return (
                  <TableRow key={m._id}>
                    <TableCell className="min-w-36"><span className="font-medium">{name}</span><span className="note block">{version}{m.created_at && `, ${day(m.created_at)}`}</span></TableCell>
                    <TableCell className="whitespace-nowrap"><Status kind={s.kind}>{s.text}</Status></TableCell>
                    <TableCell className="min-w-44"><Auc m={m} /></TableCell>
                    <TableCell>{m.data_version}<span className="note block">{m.uploaded_by ?? "không rõ ai"} tải lên</span></TableCell>
                    <TableCell className="text-right">{m.status === "active" || !can ? null : mine || !m.uploaded_by ? <span className="note">{mine ? "Bạn đã tải lên, cần người khác kích hoạt" : "Không rõ người tải lên"}</span> : (
                      <Confirm size="sm" title={`${m.status === "retired" ? "Dùng lại" : "Kích hoạt"} ${name}?`} yes={m.status === "retired" ? "Dùng lại" : "Kích hoạt"} aria-label={`${m.status === "retired" ? "Dùng lại" : "Kích hoạt"} ${name} ${version}`} done={reload}
                        run={() => send("POST", `/admin/models/${encodeURIComponent(m._id)}/activate`, { registry_version: d.registry_version })}
                        about={<><p>Mọi dự đoán mới ở mọi đơn vị sẽ dùng mô hình này{active ? `, thay cho ${modelParts(active._id).name}` : ""}. Các trang chỉ hiện dự đoán của mô hình đang dùng, nên ảnh chưa chạy lại sẽ hiện là chưa có dự đoán.</p>
                          {m.simulated || !m.onnx_file ? <p>Đây là bản giả lập: ảnh mới sẽ không dự đoán được.</p> : <p>Điểm của mô hình chưa hiệu chỉnh. AUC ở đây đo trên tập kiểm định, không phải trên ca bệnh thật.</p>}<p>Có thể quay lại mô hình cũ bằng nút “Dùng lại”.</p></>}>
                        {m.status === "retired" ? "Dùng lại" : "Kích hoạt"}
                      </Confirm>)}</TableCell>
                  </TableRow>
                );
              })}</TableBody>
            </Table>
            <p className="note">Người kích hoạt phải khác người tải lên. Mỗi lần đổi đều ghi vào nhật ký.</p>
          </Card>
        </>
      );
    }}</Board>
  );
}
