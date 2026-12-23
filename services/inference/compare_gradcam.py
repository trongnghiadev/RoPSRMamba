"""So Grad-CAM tính từ ONNX với Grad-CAM bằng autograd của PyTorch, trên 16 ảnh val và bốn mô hình đã đăng ký. Cần torch, timm.

    python -m services.inference.compare_gradcam work/lake [thư mục ghi ảnh xem thử]

Hai số chỉ để đọc, không phải tiêu chí: tương quan với bản đồ khi xáo trọng số lớp cuối (gần 1 là bản đồ không phụ thuộc mô hình) và
phần nhiệt nằm ngoài vùng đáy mắt.
"""
import os
import sys

import cv2
import numpy as np
import timm
import torch

from services.inference.gradcam import overlay
from services.inference.handler import tensor
from services.inference.models import DirStore, Models
from services.inference.try_container import load_real, ok, prob, sample
from spark.preprocess.transform import PREPROCESS_VERSION

sys.path.insert(0, "colab")
import export_onnx  # noqa: E402

N, MAX_DIFF = 16, 0.01


def torch_cam(net, x, w=None):
    """(logit, Grad-CAM chuẩn, tỉ phần). Trọng số kênh là trung bình đạo hàm của logit theo đầu vào của `global_pool`."""
    kept = []
    hook = net.model.global_pool.register_forward_pre_hook(lambda _, a: (a[0].retain_grad(), kept.append(a[0]))[0])
    with torch.enable_grad():
        z = net(torch.from_numpy(x).requires_grad_(False))[0]
        z.backward()
    hook.remove()
    a = kept[0]
    c = (a.grad.mean((2, 3), keepdim=True) * a).sum(1)[0].detach()
    up = torch.relu(c)
    return float(z.detach()), up.numpy(), float(up.sum() / c.abs().sum())


def norm(c):
    return c / c.max() if c.max() > 0 else c


def med(v):
    return f"{np.median(v):.2f} ({min(v):.2f} đến {max(v):.2f})" if v else "-"


def main(lake, out=None):
    registered, want, images = load_real(lake)
    ids = sample(images, set.intersection(*(set(v) for v in want.values())), N)
    png = {}
    for i in ids:
        with open(f"{lake}/objects/silver/pv={PREPROCESS_VERSION}/{i}.png", "rb") as f:
            png[i] = f.read()
    sheets, good = {}, True
    for m in registered:
        name, run = m["id"].split(":")
        meta, src, _ = export_onnx.find(lake, run)
        net = timm.create_model(name, pretrained=False, num_classes=1)
        net.load_state_dict(torch.load(f"{src}/best.pt", map_location="cpu", weights_only=True))
        net = export_onnx.Served(net, meta["mean"], meta["std"]).eval()
        cam = Models(DirStore(lake), PREPROCESS_VERSION, cache_dir=os.path.join("work", "cam_cache")).cam(m["id"], m["onnx_sha256"])
        head = net.model.get_classifier()
        diff, dp, dpeak, dshare, corr, outside, shares, empty = [], [], [], [], [], [], [], 0
        shuffled = torch.randperm(head.weight.shape[1], generator=torch.Generator().manual_seed(0))
        for i in ids:
            x = tensor(png[i])
            z, c, share = cam(x)
            zt, ct, st = torch_cam(net, x)
            diff.append(np.abs(norm(c) - norm(ct)).max())
            dpeak.append(abs(c.max() - ct.max()))
            dshare.append(abs(share - st))
            dp.append(max(abs(prob(z) - prob(zt)), abs(prob(z) - prob(want[m["id"]][i]))))
            sheets.setdefault(i, []).append(overlay(png[i], c, share))
            shares.append((prob(z), share))
            empty += c.max() <= 0
            if c.max() <= 0:
                continue
            w = head.weight.data.clone()
            head.weight.data = w[:, shuffled]
            r = torch_cam(net, x)[1]
            head.weight.data = w
            if r.std() > 0 and c.std() > 0:
                corr.append(np.corrcoef(c.ravel(), r.ravel())[0, 1])
            retina = (x[0].max(0) > 15).astype(np.float32)
            h = cv2.resize(c.astype(np.float32), retina.shape[::-1], interpolation=cv2.INTER_LINEAR)
            outside.append(float((h * (1 - retina)).sum() / h.sum()))
        fine = max(diff) <= MAX_DIFF and max(dp) < 1e-4 and max(dpeak) <= MAX_DIFF and max(dshare) <= MAX_DIFF
        good &= fine
        print(f"{'đạt ' if fine else 'HỎNG'} {m['id']}: bản đồ lệch tối đa {max(diff):.1e}, xác suất {max(dp):.1e}, đỉnh {max(dpeak):.1e} logit, tỉ phần {max(dshare):.1e}; rỗng {empty}/{N}; "
              f"tương quan khi xáo {np.median(corr):.2f}; ngoài đáy mắt {np.median(outside):.0%} (tối đa {max(outside):.0%}); "
              f"tỉ phần: p<0,5 {med([s for p, s in shares if p < 0.5])}, p≥0,5 {med([s for p, s in shares if p >= 0.5])}", flush=True)
    if out:
        os.makedirs(out, exist_ok=True)
        rows = [np.hstack([cv2.resize(cv2.imdecode(np.frombuffer(b, np.uint8), 1), (256, 256)) for b in (png[i], *sheets[i])]) for i in ids]
        cv2.imwrite(os.path.join(out, "gradcam.jpg"), np.vstack(rows))
        for i in ids:
            print(i[:12], images[i]["source"], "ROP" if images[i]["labels"]["unified"]["rop_binary"] else "không",
                  [f"{prob(want[m['id']][i]):.2f}" for m in registered])
    ok(good, "Grad-CAM từ ONNX khớp PyTorch")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(*sys.argv[1:])
