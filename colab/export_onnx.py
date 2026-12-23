"""Xuất CNN đã huấn luyện sang ONNX, nén INT8 và viết model card (đề tài §6.7, §6.8). Chạy trên CPU, cần onnx, onnxruntime, timm.

Đầu vào của tệp ONNX là ảnh uint8 N×3×512×512 đã tiền xử lý (pv-0.1); chia 255 và chuẩn hóa nằm trong đồ thị, vì mỗi mô hình có
mean/std riêng. Đầu ra là logit. Chỉ đọc train (hiệu chỉnh INT8) và val; test để dành đến khi khóa mô hình.
    python colab/export_onnx.py export  work/lake d057bbc6ed34   -> landing/_colab/kind=model/dv=…/model=…/version=…/
    python colab/export_onnx.py measure work/lake d057bbc6ed34   -> val_onnx.csv, có thể ngắt và chạy tiếp
    python colab/export_onnx.py speed   work/lake d057bbc6ed34   -> speed.json, chạy một mình
    python colab/export_onnx.py card    work/lake d057bbc6ed34   -> metrics.json, model_card.md, _manifest.json
"""
import copy
import csv
import glob
import hashlib
import io
import json
import os
import shutil
import sys
import time

import numpy as np
import torch
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import train_cnn as tcnn  # noqa: E402

OPSET, TOL = 17, 1e-4
N_PARITY, N_CALIB = 64, 128
FILES = {"fp32": "model.onnx", "int8_dynamic": "model.int8-dynamic.onnx", "int8_static": "model.int8-static.onnx"}
MAX_DROP, MIN_SPEEDUP = 0.01, 1.5       # INT8 chỉ được chọn khi AUC không giảm quá mức này và nhanh hơn chừng này


class Served(torch.nn.Module):
    """uint8 → logit, gộp phần chuẩn hóa vào mô hình."""
    def __init__(self, model, mean, std):
        super().__init__()
        self.model = model
        self.register_buffer("mean", torch.tensor(mean).view(1, 3, 1, 1) * 255)
        self.register_buffer("std", torch.tensor(std).view(1, 3, 1, 1) * 255)

    def forward(self, image):
        return self.model((image.float() - self.mean) / self.std).squeeze(1)


@torch.no_grad()
def flush_tiny(model, eps=1e-20):
    """Đưa trọng số |w| < eps về 0, trả số trọng số đã đổi. Weight decay kéo kênh chết về cỡ 1e-38 trở xuống (số denormal), CPU tính
    chậm nhiều lần và hệ số co giãn INT8 của kênh đó cũng gần 0. Không đổi kết quả: `parity` so với trọng số gốc."""
    n = 0
    for v in model.state_dict().values():
        if v.is_floating_point():
            tiny = (v != 0) & (v.abs() < eps)
            n += int(tiny.sum())
            v[tiny] = 0
    return n


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def pixels(rows):
    return np.stack([np.array(Image.open(io.BytesIO(d)).convert("RGB"), dtype=np.uint8).transpose(2, 0, 1) for d, _ in rows])


def spread(rows, n, seed=0):
    """n ảnh rải đều các ô nguồn × nhãn, ưu tiên mỗi nhóm bệnh nhân một ảnh."""
    rng, cells = np.random.default_rng(seed), {}
    for i in rng.permutation(len(rows)):
        m = rows[i][1]
        cells.setdefault((m["source"], m["rop_binary"]), []).append(int(i))
    for key, idx in cells.items():
        seen, first, rest = set(), [], []
        for i in idx:
            g = rows[i][1]["split_group"]
            (rest if g in seen else first).append(i)
            seen.add(g)
        cells[key] = first + rest
    out, k = [], 0
    while len(out) < min(n, len(rows)):
        out += [c[k] for _, c in sorted(cells.items()) if k < len(c)]
        k += 1
    return [rows[i] for i in out[:n]]


def session(path, threads=0, level="all"):
    """`level`: mức tối ưu đồ thị. Không mức nào nhanh nhất cho mọi mô hình, nên `cmd_speed` đo cả hai."""
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    o.graph_optimization_level = getattr(ort.GraphOptimizationLevel, f"ORT_ENABLE_{level.upper()}")
    return ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])


def logits(sess, rows, batch=8):
    return np.concatenate([sess.run(["logit"], {"image": pixels(rows[i:i + batch])})[0] for i in range(0, len(rows), batch)])


def prob(z):
    return np.exp(-np.logaddexp(0, -np.asarray(z, dtype=np.float64)))


def export(net, path, size):
    import onnx
    net.eval()
    x = torch.zeros(2, 3, size, size, dtype=torch.uint8)
    torch.onnx.export(net, (x,), path, opset_version=OPSET, input_names=["image"], output_names=["logit"], dynamo=False,
                      dynamic_axes={"image": {0: "n"}, "logit": {0: "n"}})
    onnx.checker.check_model(path, full_check=True)


@torch.no_grad()
def parity(net, sess, rows):
    """Sai khác lớn nhất giữa PyTorch và ONNX Runtime, theo xác suất và theo logit."""
    net.eval()
    a = np.concatenate([net(torch.from_numpy(pixels(rows[i:i + 8]))).numpy() for i in range(0, len(rows), 8)])
    b = logits(sess, rows)
    return {"n": len(rows), "max_prob": float(np.abs(prob(a) - prob(b)).max()), "max_logit": float(np.abs(a - b).max())}


def quantize(fp32, out, calib, kind):
    from onnxruntime.quantization import CalibrationDataReader, CalibrationMethod, QuantFormat, QuantType, quantize_dynamic, quantize_static
    from onnxruntime.quantization.shape_inference import quant_pre_process
    if kind == "int8_dynamic":
        return quantize_dynamic(fp32, out, weight_type=QuantType.QUInt8)

    class Reader(CalibrationDataReader):
        it = iter([{"image": pixels([r])} for r in calib])

        def get_next(self):
            return next(self.it, None)

    pre = out + ".pre"
    quant_pre_process(fp32, pre)
    quantize_static(pre, out, Reader(), quant_format=QuantFormat.QDQ, per_channel=True, reduce_range=True,
                    activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8, calibrate_method=CalibrationMethod.MinMax)
    os.remove(pre)


def load_split(lake, dv, split):
    man = json.load(open(f"{lake}/shards/{dv}/manifest.json", encoding="utf-8"))
    rows = []
    for s in (s for s in man["shards"] if s["split"] == split):
        if sha256(f"{lake}/{s['uri']}") != s["sha256"]:
            raise ValueError(f"{s['uri']}: SHA256 khác manifest")
        rows += tcnn.read_tar(f"{lake}/{s['uri']}")
    if len(rows) != man["counts"][split]:
        raise ValueError(f"{split}: {len(rows)} ảnh, manifest ghi {man['counts'][split]}")
    return rows


def find(lake, run):
    hit = glob.glob(f"{lake}/landing/_colab/kind=checkpoint/dv=*/model=*/run={run}")
    if len(hit) != 1:
        raise SystemExit(f"{run}: tìm thấy {len(hit)} lần huấn luyện")
    src = hit[0].replace("\\", "/")
    m = json.load(open(f"{src}/metrics.json", encoding="utf-8"))
    if sha256(f"{src}/best.pt") != m["best_pt_sha256"]:
        raise ValueError(f"{src}/best.pt: SHA256 khác metrics.json")
    out = f"{lake}/landing/_colab/kind=model/dv={m['data_version']}/model={m['model']}/version={run}"
    os.makedirs(out, exist_ok=True)
    return m, src, out


def exported(out):
    """Các tệp trong export.json, dừng nếu tệp trên đĩa không còn đúng SHA256 (xuất lại dở dang)."""
    files = json.load(open(f"{out}/export.json", encoding="utf-8"))["files"]
    for i in files.values():
        if sha256(f"{out}/{i['name']}") != i["sha256"]:
            raise ValueError(f"{out}/{i['name']}: khác export.json, chạy lại export")
    return files


def write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def cmd_export(lake, run):
    import onnx
    import onnxruntime
    import timm
    m, src, out = find(lake, run)
    net = timm.create_model(m["model"], pretrained=False, num_classes=1, drop_rate=m["config"]["drop_rate"])
    net.load_state_dict(torch.load(f"{src}/best.pt", map_location="cpu", weights_only=True))
    net = Served(net, m["mean"], m["std"])
    paths = {k: f"{out}/{f}" for k, f in FILES.items()}
    clean = copy.deepcopy(net)
    flushed = flush_tiny(clean)
    export(clean, paths["fp32"], m["config"]["size"])
    diff = parity(net, session(paths["fp32"]), spread(load_split(lake, m["data_version"], "val"), N_PARITY))
    print(f"{m['model']}: PyTorch và ONNX lệch tối đa {diff['max_prob']:.2e} (xác suất), {diff['max_logit']:.2e} (logit); "
          f"{flushed} trọng số cực nhỏ về 0")
    if diff["max_prob"] >= TOL:
        raise SystemExit(f"lệch từ {TOL} trở lên, không dùng tệp này")
    calib = spread(load_split(lake, m["data_version"], "train"), N_CALIB)
    for kind in ("int8_dynamic", "int8_static"):
        quantize(paths["fp32"], paths[kind], calib, kind)
    write_json(f"{out}/export.json", {
        "parity": diff, "flushed_weights": flushed, "opset": OPSET, "calibration_image_ids": [r[1]["image_id"] for r in calib],
        "files": {k: {"name": FILES[k], "sha256": sha256(p), "bytes": os.path.getsize(p)} for k, p in paths.items()},
        "torch": torch.__version__, "timm": timm.__version__, "onnx": onnx.__version__, "onnxruntime": onnxruntime.__version__})
    print({k: f"{os.path.getsize(p) / 1e6:.1f} MB" for k, p in paths.items()})


def cmd_measure(lake, run, threads=2):
    """Logit của mọi ảnh val cho từng tệp; dòng đã có thì bỏ qua, nên ngắt giữa chừng chạy lại được."""
    m, _, out = find(lake, run)
    files = exported(out)
    rows, path = load_split(lake, m["data_version"], "val"), f"{out}/val_onnx.csv"
    done = read_logits(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        for kind, info in files.items():
            sess = session(f"{out}/{info['name']}", threads)
            left = [r for r in rows if (info["sha256"], r[1]["image_id"]) not in done]
            for i in range(0, len(left), 8):
                part = left[i:i + 8]
                w.writerows([info["sha256"], r[1]["image_id"], repr(float(z))] for r, z in zip(part, logits(sess, part)))
                f.flush()
            print(m["model"], kind, len(rows), "ảnh")


def read_logits(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    if text and not text.endswith("\n"):                     # dòng cuối ghi dở khi bị ngắt
        text = text[:text.rfind("\n") + 1]
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return {(a, b): float(c) for a, b, c in csv.reader(io.StringIO(text))}


def cmd_speed(lake, run, n=9, threads=(1, 4), levels=("all", "extended")):
    """Độ trễ một ảnh. Mỗi tệp lấy mức tối ưu nhanh nhất của chính nó. Các tệp chạy xen kẽ để tải nền ảnh hưởng đều."""
    m, _, out = find(lake, run)
    files = exported(out)
    x = pixels(spread(load_split(lake, m["data_version"], "val"), 1))
    res = {}
    for t in threads:
        ss = {(k, v): session(f"{out}/{i['name']}", t, v) for k, i in files.items() for v in levels}
        ms = {k: [] for k in ss}
        for r in range(n + 1):
            for k, s in ss.items():
                t0 = time.perf_counter()
                s.run(None, {"image": x})
                if r:                                        # vòng đầu để làm nóng
                    ms[k].append((time.perf_counter() - t0) * 1000)
        p50 = {k: float(np.median(v)) for k, v in ms.items()}
        res[str(t)] = {k: {"p50_ms": p50[k, best], "level": best, "p50_by_level": {v: p50[k, v] for v in levels}}
                       for k in files for best in [min(levels, key=lambda v: p50[k, v])]}
        print(m["model"], f"{t} luồng:", {k: f"{v['p50_ms']:.0f} ms ({v['level']})" for k, v in res[str(t)].items()}, flush=True)
    write_json(f"{out}/speed.json", {"n": n, "threads": res, "files": {k: i["sha256"] for k, i in files.items()}})


def compare(y, groups, base, new, n=2000, seed=0):
    """Hiệu AUC (new − base) và CI 95 % bootstrap theo nhóm bệnh nhân, cùng mẫu cho hai bên."""
    y, base, new = np.asarray(y), np.asarray(base), np.asarray(new)
    _, g = np.unique(np.asarray(groups), return_inverse=True)
    idx = [np.flatnonzero(g == k) for k in range(g.max() + 1)]
    rng, d = np.random.default_rng(seed), []
    for _ in range(n):
        i = np.concatenate([idx[k] for k in rng.integers(0, len(idx), len(idx))])
        a, b = tcnn.auc(y[i], new[i]), tcnn.auc(y[i], base[i])
        if a is not None:
            d.append(a - b)
    return {"diff": tcnn.auc(y, new) - tcnn.auc(y, base), "ci95": [float(v) for v in np.percentile(d, [2.5, 97.5])]}


def choose(int8, speedup):
    """Tệp đem phục vụ: INT8 nhanh nhất trong số đạt cả hai điều kiện, không có thì FP32."""
    ok = [k for k in int8 if int8[k]["vs_fp32"]["ci95"][0] > -MAX_DROP and speedup[k] >= MIN_SPEEDUP]
    return max(ok, key=speedup.get) if ok else "fp32"


CARD = """# {model}, phiên bản {run}

Phân loại ảnh đáy mắt trẻ sinh non: có hay không có bệnh võng mạc trẻ sinh non (ROP). Mô hình nghiên cứu, **không phải thiết bị
y tế và không thay bác sĩ**.

## Dùng thế nào

- Tệp phục vụ: `{served}`. Đầu vào `image`: uint8 N×3×{size}×{size}, RGB, đã tiền xử lý `{pv}`; chuẩn hóa nằm sẵn trong tệp.
- ONNX Runtime CPU: đặt mức tối ưu đồ thị `{level}`, nhanh nhất cho tệp này khi đo.
- Đầu ra `logit`: xác suất = 1 / (1 + e^(−logit)), **chưa hiệu chỉnh**.
- Không dùng cho: trẻ đủ tháng, bệnh khác ROP, phân độ hay quyết định điều trị, ảnh chưa qua kiểm tra chất lượng.

## Dữ liệu

`{dv}` (checksum `{ck}`), chia theo bệnh nhân; huấn luyện {n_train} ảnh, val {n} ảnh ({pos} dương, {groups} nhóm bệnh nhân).

## Kết quả trên val

AUC {auc} (CI 95 % {ci}, bootstrap theo nhóm bệnh nhân). Epoch được chọn trên chính val nên số này lạc quan; chưa chạy trên test.

| Nhóm | Ảnh | Dương | AUC |
|---|---|---|---|
{table}

"-": ít hơn {min_class} ảnh ở một lớp, không báo AUC.

## Tệp

PyTorch và ONNX lệch tối đa {parity} theo xác suất trên {n_parity} ảnh val.

| Tệp | Dung lượng | AUC val | Chênh so với FP32 (CI 95 %) | Tốc độ so với FP32 |
|---|---|---|---|---|
{files}

Tốc độ đo một ảnh, một luồng, trên máy cá nhân; chỉ để so các tệp với nhau.

## Giới hạn

- Ảnh dương của val đến từ ít bệnh nhân, nên khoảng tin cậy rộng, nhất là khi tách theo thiết bị.
- AUC thay đổi nhiều theo nguồn và thiết bị (bảng trên). Chưa kiểm chứng với thiết bị không có trong bảng.
- Nhãn lấy từ các bộ dữ liệu công khai, chưa được bác sĩ của đề tài đọc lại.
"""


def vn(v, d=3):
    return "-" if v is None else f"{v:.{d}f}".replace(".", ",").replace("-", "−")


def cmd_card(lake, run):
    m, src, out = find(lake, run)
    ex, sp = (json.load(open(f"{out}/{f}.json", encoding="utf-8")) for f in ("export", "speed"))
    files = ex["files"]
    for k, i in files.items():
        if sha256(f"{out}/{i['name']}") != i["sha256"] or sp["files"][k] != i["sha256"]:
            raise ValueError(f"{i['name']}: khác tệp đã đo")
    rows, z = load_split(lake, m["data_version"], "val"), read_logits(f"{out}/val_onnx.csv")
    y, groups = [r[1]["rop_binary"] for r in rows], [r[1]["split_group"] for r in rows]
    z = {k: np.array([z[i["sha256"], r[1]["image_id"]] for r in rows]) for k, i in files.items()}
    with open(f"{src}/val_probs.csv", encoding="utf-8", newline="") as f:
        t4 = {r["image_id"]: float(r["logit"]) for r in csv.DictReader(f)}
    t4 = np.array([t4[r[1]["image_id"]] for r in rows])
    val = {k: {"auc": tcnn.auc(y, v), "auc_ci95": tcnn.auc_ci(y, v, groups), "by_source": tcnn.by(rows, v, "source"),
               "by_device": tcnn.by(rows, v, "device"), "max_prob_diff": float(np.abs(prob(v) - prob(z["fp32"])).max()),
               "flips_at_0.5": int(((v >= 0) != (z["fp32"] >= 0)).sum())} for k, v in z.items()}
    for k in val:
        if k != "fp32":
            val[k]["vs_fp32"] = compare(y, groups, z["fp32"], z[k])
    one = sp["threads"]["1"]
    speedup = {k: one["fp32"]["p50_ms"] / one[k]["p50_ms"] for k in files}
    served = choose({k: v for k, v in val.items() if k != "fp32"}, speedup)
    d = np.abs(prob(z["fp32"]) - prob(t4))
    metrics = {"model_name": m["model"], "model_version": run, "task": m["task"], "served": served, "val": val, "n": len(y), "pos": sum(y),
               "groups": len(set(groups)), "speedup_1_thread": speedup, "speed": sp["threads"], "graph_optimization": one[served]["level"],
               "parity": ex["parity"],
               "vs_t4_fp16": {"max_prob": float(d.max()), "auc_t4": tcnn.auc(y, t4)}, "config": m["config"], "best_epoch": m["best_epoch"]}
    write_json(f"{out}/metrics.json", metrics)
    v = val[served]
    table = "\n".join(f"| {k} | {g['n']} | {g['pos']} | {vn(g['auc'])} |" for part in ("by_source", "by_device") for k, g in v[part].items())
    ftab = "\n".join(
        f"| `{i['name']}`{' (phục vụ)' if k == served else ''} | {vn(i['bytes'] / 1e6, 1)} MB | {vn(val[k]['auc'])} | "
        + ("- | - |" if k == "fp32" else f"{vn(val[k]['vs_fp32']['diff'])} ({' đến '.join(vn(c) for c in val[k]['vs_fp32']['ci95'])}) | {vn(speedup[k], 1)} lần |")
        for k, i in files.items())
    with open(f"{out}/model_card.md", "w", encoding="utf-8", newline="\n") as f:
        f.write(CARD.format(model=m["model"], run=run, served=files[served]["name"], level=one[served]["level"], size=m["config"]["size"], pv=m["preprocess_version"],
                            dv=m["data_version"], ck=m["data_checksum"][:12], n_train=m["n_train"], n=len(y), pos=sum(y), groups=len(set(groups)),
                            auc=vn(v["auc"]), ci=" đến ".join(vn(c) for c in v["auc_ci95"]), table=table, min_class=tcnn.MIN_CLASS,
                            parity=f"{ex['parity']['max_prob']:.1e}".replace(".", ","), n_parity=ex["parity"]["n"], files=ftab))
    shutil.copyfile(f"{src}/best.pt", f"{out}/model.pt")
    names = [i["name"] for i in files.values()] + ["model.pt", "metrics.json", "model_card.md", "export.json"]
    write_json(f"{out}/_manifest.json", {                       # ghi sau cùng: có tệp này là đủ bộ
        "kind": "model", "complete": True, "model_name": m["model"], "model_version": run, "data_version": m["data_version"],
        "data_checksum": m["data_checksum"], "preprocess_version": m["preprocess_version"], "onnx_file": files[served]["name"],
        "onnx_sha256": files[served]["sha256"], "graph_optimization": one[served]["level"], "best_pt_sha256": m["best_pt_sha256"], "train_code_sha256": m["train_code_sha256"],
        "files": {n: sha256(f"{out}/{n}") for n in names}, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    print(f"{m['model']}: phục vụ {served};", {k: (vn(v["auc"]), f"{speedup[k]:.2f}x") for k, v in val.items()}, f"lệch T4 {d.max():.1e}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 4 or sys.argv[1] not in ("export", "measure", "speed", "card"):
        sys.exit(__doc__)
    for r in sys.argv[3:]:
        {"export": cmd_export, "measure": cmd_measure, "speed": cmd_speed, "card": cmd_card}[sys.argv[1]](sys.argv[2], r)
