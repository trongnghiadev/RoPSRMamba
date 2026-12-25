import { Boxes, Hourglass, ListChecks } from "lucide-react";
import { Confirm } from "@/components/Confirm";
import { Notice, Origin, Status } from "@/components/Common";
import { Card, CardHead, Grid, Stat } from "@/components/Card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type Model, MODEL_STATES, modelParts, type ModelsData, nameOf } from "@/lib/admin";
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
      const next = d.models.filter((m) => m.status === "candidate"), fake = (list: Model[]) => list.some((m) => m.simulated) && <Origin of="simulated" />;
      return (
        <>
          <Grid>
            <Stat tone="model" name="Đang dùng" icon={Boxes} value={active ? modelParts(active._id).name : "—"} mark={active?.simulated && <Origin of="simulated" />} unit={active ? `Phiên bản ${modelParts(active._id).version}, huấn luyện trên ${active.data_version}. ${nameOf(d.names, active.uploaded_by) ?? "Không rõ ai"} tải lên, ${nameOf(d.names, active.activated_by) ?? "không rõ ai"} kích hoạt.` : "Chưa mô hình nào được kích hoạt nên hệ thống chưa dự đoán được."} />
            <Stat tone="model" name="Đã đăng ký" icon={ListChecks} mark={fake(d.models)} value={int(d.models.length)} unit={`mô hình, ${int(d.models.filter((m) => m.status === "retired").length)} đã được thay`} />
            <Stat tone="flow" name="Chờ kích hoạt" icon={Hourglass} mark={fake(next)} value={int(next.length)} unit="mô hình cần người thứ hai bấm kích hoạt" />
          </Grid>
          {active?.simulated && <Notice kind="warning">Đang dùng bản giả lập: dự đoán hiện có do dữ liệu mẫu tạo ra và ảnh mới không được dự đoán. Kích hoạt một mô hình thật bên dưới để dự đoán ảnh mới.</Notice>}
          <Card>
            <CardHead title="Các mô hình đã đăng ký" about="Người kích hoạt phải khác người tải lên. Mỗi lần đổi đều ghi vào nhật ký." />
            <Table label="Các mô hình đã đăng ký">
              <TableHeader><tr><TableHead>Mô hình</TableHead><TableHead>Trạng thái</TableHead><TableHead>AUC trên tập kiểm định</TableHead><TableHead>Huấn luyện trên</TableHead><TableHead><span className="sr-only">Thao tác</span></TableHead></tr></TableHeader>
              <TableBody>{d.models.map((m) => {
                const { name, version } = modelParts(m._id), s = MODEL_STATES[m.status], mine = m.uploaded_by === me.id;
                return (
                  <TableRow key={m._id}>
                    <TableCell className="min-w-36"><span className="font-medium">{name}</span><span className="note block">{version}{m.created_at && `, ${day(m.created_at)}`}</span></TableCell>
                    <TableCell className="whitespace-nowrap"><Status kind={s.kind}>{s.text}</Status></TableCell>
                    <TableCell className="min-w-44"><Auc m={m} /></TableCell>
                    <TableCell>{m.data_version}<span className="note block">{nameOf(d.names, m.uploaded_by) ?? "không rõ ai"} tải lên</span></TableCell>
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
          </Card>
        </>
      );
    }}</Board>
  );
}
