"""Grad-CAM từ tệp ONNX đã đăng ký, không cần PyTorch hay xuất lại mô hình.

Bản đồ đặc trưng A là đầu vào của GlobalAveragePool cuối cùng. Phần sau nó (đầu ra) chỉ phụ thuộc p = trung bình của A, nên
∂logit/∂A[k,y,x] = (∂logit/∂p[k]) / (H·W): chỉ cần đạo hàm của đầu ra nhỏ này, tính bằng sai phân trung tâm. Đầu ra tuyến tính
thì sai phân cho đúng trọng số của nó.
"""
import cv2
import numpy as np

STEP = 0.05
QUALITY = 85
# Từ ít tới nhiều. Thang trên trang web (--color-cam-* trong web/src/styles/tokens.css) phải giống hệt, web/tests/tokens.test.ts kiểm.
COLORS = ("#172554", "#1d4ed8", "#0ea5e9", "#67e8f9")
ALPHA = 0.6                    # độ đậm của màu ở chỗ nhiều nhất


def ramp(colors):
    """256 màu BGR, nội suy đều giữa các mã màu như linear-gradient của CSS."""
    rgb = np.array([[int(c[i:i + 2], 16) for i in (5, 3, 1)] for c in colors], np.float64)
    at = np.linspace(0, len(colors) - 1, 256)
    return np.stack([np.interp(at, np.arange(len(colors)), rgb[:, i]) for i in range(3)], 1)


RAMP = ramp(COLORS)


def split(model):
    """(mô hình có thêm hai đầu ra A và p, mô hình đầu ra p → logit, tên tầng A)."""
    from onnx import ModelProto, TensorProto, helper
    g = model.graph
    at = max((i for i, n in enumerate(g.node) if n.op_type == "GlobalAveragePool"), default=None)
    if at is None:
        raise ValueError("mô hình không có GlobalAveragePool")
    a, p = g.node[at].input[0], g.node[at].output[0]
    tail = list(g.node[at + 1:])
    weights = {t.name for t in g.initializer}
    known = {p, ""} | weights | {o for n in tail for o in n.output}
    if any(i not in known for n in tail for i in n.input):
        raise ValueError("đầu ra của mô hình không chỉ phụ thuộc bước gộp")
    used = {i for n in tail for i in n.input}
    head = helper.make_model(
        helper.make_graph(tail, "head", [helper.make_tensor_value_info(p, TensorProto.FLOAT, None)],
                          [helper.make_tensor_value_info("logit", TensorProto.FLOAT, None)], [t for t in g.initializer if t.name in used]),
        opset_imports=list(model.opset_import), ir_version=model.ir_version)
    full = ModelProto()
    full.CopyFrom(model)
    full.graph.output.extend(helper.make_tensor_value_info(n, TensorProto.FLOAT, None) for n in (a, p))
    return full, head, a


class GradCam:
    def __init__(self, path, open_session):
        import onnx
        full, head, self.layer = split(onnx.load(path))
        self.full, self.head = open_session(full.SerializeToString()), open_session(head.SerializeToString())

    def __call__(self, x):
        """x: uint8 1×3×H×W. Trả (logit, bản đồ h×w ≥ 0 theo đơn vị logit, tỉ phần). Tỉ phần là phần đẩy điểm lên trong tổng các đóng góp
        lên và xuống: gần 1 khi hầu hết ảnh ủng hộ có ROP, gần 0 khi hầu hết ủng hộ không."""
        logit, a, p = self.full.run(None, {"image": x})
        k = p.shape[1]
        d = (np.eye(k, dtype=np.float32) * STEP).reshape(k, *p.shape[1:])
        z = self.head.run(None, {self.head.get_inputs()[0].name: np.concatenate([p + d, p - d])})[0].astype(np.float64)
        w = (z[:k] - z[k:]) / (2 * STEP)
        cam = np.tensordot(w, a[0].astype(np.float64), 1) / a[0, 0].size
        up, total = np.maximum(cam, 0), np.abs(cam).sum()
        return float(logit[0]), up, float(up.sum() / total) if total > 0 else 0.0


def overlay(png, cam, share):
    """Ảnh sau tiền xử lý phủ bản đồ nhiệt, WebP. Vùng không có nhiệt giữ nguyên màu ảnh; bản đồ rỗng thì trả nguyên ảnh.

    Độ đậm nhân với `share`. Grad-CAM thường chia cho giá trị lớn nhất của chính nó, nên ảnh gần như chắc chắn không ROP vẫn hiện
    vùng màu đậm như ảnh có ROP."""
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if cam.max() > 0:
        h = share * cv2.resize((cam / cam.max()).astype(np.float32), img.shape[1::-1], interpolation=cv2.INTER_LINEAR)
        a = ALPHA * h[..., None]
        img = (img * (1 - a) + RAMP[(h * 255).round().astype(np.uint8)] * a).round().astype(np.uint8)
    ok, buf = cv2.imencode(".webp", img, [cv2.IMWRITE_WEBP_QUALITY, QUALITY])
    if not ok:
        raise RuntimeError("không ghi được WebP")
    return buf.tobytes()
