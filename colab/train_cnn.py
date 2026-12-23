"""Huấn luyện CNN phân loại ROP (`rop_binary`) trên shard của một `data_version` (đề tài §6.7).

- Chỉ đọc split train và val. Test và test ngoài để dành cho lúc mô hình đã khóa.
- Checkpoint sau mỗi epoch là một tệp duy nhất (trọng số, optimizer, scaler, lịch sử, trọng số tốt nhất), nên mất phiên lúc nào
  cũng còn một trạng thái nhất quán. Mọi ngẫu nhiên suy ra từ (seed, epoch): chạy tiếp cho cùng kết quả như chạy liền
  (trên GPU còn sai khác nhỏ do phép tính không xác định).
Notebook `train_cnn.ipynb` nhúng nguyên tệp này; sửa ở đây rồi chạy `python colab/make_train_nb.py`.
"""
import copy
import hashlib
import io
import json
import math
import tarfile
import time
from collections import Counter

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch.utils.data import DataLoader, Dataset

DEFAULTS = {"size": 512, "batch": 32, "epochs": 15, "patience": 5, "lr": 3e-4, "weight_decay": 1e-2, "warmup_epochs": 1,
            "drop_rate": 0.2, "clip": 1.0, "rotate": 15, "jitter": 0.2, "seed": 42,
            "balance": 0}               # 0: mỗi ảnh một lần mỗi epoch; 1: mỗi nhóm bệnh nhân bằng nhau trong ô nguồn × nhãn; 0,5: ở giữa
CODE_VERSION = 1                        # tăng khi đổi cách huấn luyện, để không nối tiếp checkpoint của mã cũ
MIN_CLASS = 10                          # ít hơn 10 ảnh mỗi lớp thì không báo AUC của nhóm đó


def read_tar(path):
    """[(png bytes, metadata)] theo thứ tự trong shard J8."""
    out = []
    with tarfile.open(path) as t:
        png = None
        for m in t:
            key, ext = m.name.rsplit(".", 1)
            data = t.extractfile(m).read()
            if ext == "png":
                if png is not None:
                    raise ValueError(f"{path}: {png[0]} thiếu json")
                png = (key, data)
                continue
            meta = json.loads(data)
            if png is None or png[0] != key or meta["image_id"] != key:
                raise ValueError(f"{path}: {m.name} không đi liền ảnh cùng tên")
            if meta["rop_binary"] not in (0, 1):
                raise ValueError(f"{path}: {key} không có rop_binary")
            out.append((png[1], meta))
            png = None
        if png is not None:
            raise ValueError(f"{path}: {png[0]} thiếu json")
    return out


def check_splits(train, val):
    """Chặn rò rỉ ngay trước khi huấn luyện, không chỉ tin vào J7."""
    for name, rows in (("train", train), ("val", val)):
        wrong = {m["split"] for _, m in rows} - {name}
        if wrong:
            raise ValueError(f"shard {name} chứa split {wrong}")
    for k in ("image_id", "split_group"):
        both = {m[k] for _, m in train} & {m[k] for _, m in val}
        if both:
            raise ValueError(f"{len(both)} {k} nằm ở cả train và val")


class Images(Dataset):
    """Ảnh nén giữ trong RAM (train + val khoảng 1,8 GB), giải mã ở worker: xáo được toàn cục, không phụ thuộc cách đóng gói."""
    def __init__(self, rows, order=None):
        self.rows, self.order = rows, range(len(rows)) if order is None else order

    def __len__(self):
        return len(self.order)

    def __getitem__(self, i):
        data, meta = self.rows[int(self.order[i])]
        a = np.array(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.uint8)
        return torch.from_numpy(a).permute(2, 0, 1), meta["rop_binary"]


def batches(rows, cfg, workers, order=None, drop_last=False):
    return DataLoader(Images(rows, order), batch_size=cfg["batch"], num_workers=workers, drop_last=drop_last,
                      pin_memory=torch.cuda.is_available())


def to_input(x, size, dev):
    """uint8 → float [0, 1], đổi cỡ nếu cần. Chuẩn hóa làm sau augment."""
    x = x.to(dev, non_blocking=True).float().div_(255)
    return x if x.shape[-1] == size else F.interpolate(x, (size, size), mode="bilinear", antialias=True, align_corners=False)


def normalize(x, norm):
    mean, std = (torch.tensor(v, device=x.device).view(1, 3, 1, 1) for v in norm)
    return (x - mean) / std


def flip_rotate(a, fx, fy):
    """Ma trận affine 2×3 = xoay góc `a` nhân lật (fx, fy = ±1): luôn trực giao nên không làm méo ảnh."""
    zero = torch.zeros_like(a)
    return torch.stack([torch.stack([fx * a.cos(), -fy * a.sin(), zero], 1), torch.stack([fx * a.sin(), fy * a.cos(), zero], 1)], 1)


def augment(x, gen, cfg):
    """Lật ngang/dọc, xoay ±`rotate` độ, đổi độ sáng và tương phản ±`jitter`, mỗi ảnh một tham số; viền trống là 0 (đen)."""
    n = len(x)
    u = torch.rand(n, 5, generator=gen).to(x.device)
    a = (u[:, 0] * 2 - 1) * math.radians(cfg["rotate"])
    fx, fy = (torch.where(u[:, k] < 0.5, -1.0, 1.0) for k in (1, 2))
    x = F.grid_sample(x, F.affine_grid(flip_rotate(a, fx, fy), x.shape, align_corners=False), align_corners=False)
    b, c = (1 + (u[:, k] * 2 - 1).view(-1, 1, 1, 1) * cfg["jitter"] for k in (3, 4))
    mean = x.mean((1, 2, 3), keepdim=True)
    return (((x - mean) * c + mean) * b).clamp(0, 1)


def auc(y, p):
    """AUC-ROC theo hạng (đồng hạng tính nửa); None nếu chỉ có một lớp."""
    y, p = np.asarray(y), np.asarray(p, dtype=np.float64)
    pos = int(y.sum())
    if pos in (0, len(y)):
        return None
    _, inv, cnt = np.unique(p, return_inverse=True, return_counts=True)
    rank = np.cumsum(cnt) - (cnt - 1) / 2
    return float((rank[inv][y == 1].sum() - pos * (pos + 1) / 2) / (pos * (len(y) - pos)))


def auc_ci(y, p, groups, n=1000, seed=0):
    """CI 95 % bootstrap, lấy mẫu lại theo nhóm (bệnh nhân) vì ảnh cùng nhóm không độc lập."""
    y, p = np.asarray(y), np.asarray(p)
    _, g = np.unique(np.asarray(groups), return_inverse=True)
    idx = [np.flatnonzero(g == k) for k in range(g.max() + 1)]
    rng, out = np.random.default_rng(seed), []
    for _ in range(n):
        i = np.concatenate([idx[k] for k in rng.integers(0, len(idx), len(idx))])
        v = auc(y[i], p[i])
        if v is not None:
            out.append(v)
    return [float(v) for v in np.percentile(out, [2.5, 97.5])] if out else None


def by(rows, p, key):
    """AUC theo từng giá trị của `key` (nguồn, thiết bị); nhóm quá nhỏ vẫn ghi số ảnh, `auc` là None."""
    out = {}
    names = [m[key] or "không rõ" for _, m in rows]
    y = np.array([m["rop_binary"] for _, m in rows])
    for name in sorted(set(names)):
        i = np.array([v == name for v in names])
        pos = int(y[i].sum())
        enough = min(pos, int(i.sum()) - pos) >= MIN_CLASS
        out[name] = {"n": int(i.sum()), "pos": pos, "auc": auc(y[i], np.asarray(p)[i]) if enough else None}
    return out


def sample_weights(rows, balance):
    """Số lần kỳ vọng mỗi ảnh được lấy trong một epoch. Trong từng ô nguồn × nhãn, ảnh của nhóm bệnh nhân có n ảnh nhận trọng số
    n^-balance; tổng mỗi ô giữ bằng số ảnh của ô, nên tỉ lệ nhãn và nguồn không đổi."""
    cell = [(m["source"], m["rop_binary"]) for _, m in rows]
    part = [(*c, m["split_group"]) for c, (_, m) in zip(cell, rows)]
    n_cell, n_part = Counter(cell), Counter(part)
    w = np.array([n_part[p] ** -balance for p in part], dtype=np.float64)
    total = Counter()
    for c, v in zip(cell, w):
        total[c] += v
    return w * np.array([n_cell[c] / total[c] for c in cell])


def epoch_order(rows, balance, gen):
    """Thứ tự ảnh của một epoch, luôn dài len(rows). Lấy mẫu hệ thống: ảnh có kỳ vọng e xuất hiện floor(e) hoặc ceil(e) lần,
    ít bỏ sót ảnh hơn bốc ngẫu nhiên có hoàn lại."""
    n = len(rows)
    perm = torch.randperm(n, generator=gen)
    if not balance:
        return perm.numpy()
    cum = torch.from_numpy(sample_weights(rows, balance))[perm].cumsum(0)
    at = (torch.arange(n) + torch.rand(1, generator=gen, dtype=torch.float64)) * (cum[-1] / n)
    pick = perm[torch.searchsorted(cum, at).clamp(max=n - 1)]
    return pick[torch.randperm(n, generator=gen)].numpy()


def lr_at(step, steps_per_epoch, cfg):
    """Khởi động tuyến tính rồi cosine về 0."""
    warm, total = cfg["warmup_epochs"] * steps_per_epoch, cfg["epochs"] * steps_per_epoch
    if step < warm:
        return cfg["lr"] * (step + 1) / warm
    return cfg["lr"] * 0.5 * (1 + math.cos(math.pi * (step - warm) / max(1, total - warm)))


@torch.no_grad()
def predict(model, rows, cfg, norm, workers, dev):
    """Logit (float32) theo đúng thứ tự `rows`."""
    model.eval()
    out = []
    for x, _ in batches(rows, cfg, workers):
        with torch.autocast(dev, dtype=torch.float16, enabled=dev == "cuda"):
            z = model(normalize(to_input(x, cfg["size"], dev), norm))
        out.append(z.float().squeeze(1).cpu())
    return torch.cat(out).numpy()


def run_id(name, cfg, checksum):
    """Cùng mô hình + cấu hình + dữ liệu + phiên bản mã → cùng thư mục, nên chạy lại là chạy tiếp; đổi một thứ là một lần chạy mới.
    `balance` = 0 không tính vào mã, vì huấn luyện y như trước khi có tùy chọn này: dùng lại được kết quả cũ."""
    cfg = {k: v for k, v in cfg.items() if k != "balance" or v}
    return hashlib.sha256(json.dumps([CODE_VERSION, name, cfg, checksum], sort_keys=True).encode()).hexdigest()[:12]


def fit(model, train, val, cfg, norm, load, save, workers=2, log=print, stop_after=None):
    """Huấn luyện, chọn epoch có AUC val cao nhất, dừng sớm sau `patience` epoch không tăng.
    `load()` trả bytes checkpoint hoặc None; `save(bytes)` ghi đè nguyên tử. Trả trạng thái cuối (`best` là trọng số tốt nhất)."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    check_splits(train, val)
    model.to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    scaler = torch.amp.GradScaler(dev, enabled=dev == "cuda")
    y_val = np.array([m["rop_binary"] for _, m in val])
    per_epoch = len(train) // cfg["batch"]
    if not per_epoch or auc(y_val, y_val) is None:
        raise ValueError("train ít hơn một batch, hoặc val chỉ có một lớp")
    st = {"epoch": 0, "best_epoch": 0, "best_auc": -1.0, "best": None, "history": []}
    blob = load()
    if blob:
        try:
            ck = torch.load(io.BytesIO(blob), map_location="cpu", weights_only=True)
        except MemoryError:
            raise
        except Exception as err:
            raise RuntimeError("last.pt hỏng (chép dở?): khôi phục bản trước từ lịch sử phiên bản của Drive, hoặc xóa để huấn luyện lại") from err
        model.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        scaler.load_state_dict(ck["scaler"])
        st = ck["state"]
        log(f"chạy tiếp sau epoch {st['epoch']} (AUC val tốt nhất {st['best_auc']:.4f} ở epoch {st['best_epoch']})")
    del blob
    while st["epoch"] < cfg["epochs"] and st["epoch"] - st["best_epoch"] < cfg["patience"]:
        e, t0 = st["epoch"] + 1, time.time()
        torch.manual_seed(cfg["seed"] * 1000 + e)                              # dropout
        gen = torch.Generator().manual_seed(cfg["seed"] * 1000 + e)            # xáo và augment
        order = epoch_order(train, cfg["balance"], gen)
        model.train()
        total = torch.zeros((), device=dev)
        for i, (x, y) in enumerate(batches(train, cfg, workers, order, drop_last=True)):
            for g in opt.param_groups:
                g["lr"] = lr_at((e - 1) * per_epoch + i, per_epoch, cfg)
            x = normalize(augment(to_input(x, cfg["size"], dev), gen, cfg), norm)
            y = y.to(dev, non_blocking=True).float()
            with torch.autocast(dev, dtype=torch.float16, enabled=dev == "cuda"):
                z = model(x).squeeze(1)
            loss = F.binary_cross_entropy_with_logits(z.float(), y)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), cfg["clip"])
            scaler.step(opt)
            scaler.update()
            total += loss.detach()
        train_loss = float(total) / per_epoch
        z = predict(model, val, cfg, norm, workers, dev)
        if not (math.isfinite(train_loss) and np.isfinite(z).all()):
            raise FloatingPointError(f"epoch {e}: loss hoặc logit không hữu hạn; checkpoint epoch trước còn nguyên. "
                                     "Chạy lại dễ gặp đúng chỗ này; giảm lr hoặc đổi seed trong CONFIG")
        row = {"epoch": e, "train_loss": train_loss, "val_auc": auc(y_val, z), "seconds": round(time.time() - t0, 1),
               "val_loss": float(F.binary_cross_entropy_with_logits(torch.from_numpy(z), torch.from_numpy(y_val).float()))}
        st["history"].append(row)
        st["epoch"] = e
        if row["val_auc"] > st["best_auc"]:
            st.update(best_auc=row["val_auc"], best_epoch=e,
                      best={k: v.detach().cpu().clone() for k, v in model.state_dict().items()})
        save(dump({"model": model.state_dict(), "opt": opt.state_dict(), "scaler": scaler.state_dict(), "state": st}))
        log(f"epoch {e:2}: loss train {train_loss:.4f}, val {row['val_loss']:.4f}; AUC val {row['val_auc']:.4f}; {row['seconds']:.0f} s")
        if stop_after == e:
            break
    return st


def dump(obj):
    buf = io.BytesIO()
    torch.save(obj, buf)
    return buf.getvalue()


def evaluate(model, st, val, cfg, norm, workers=2):
    """Nạp trọng số tốt nhất, trả (chỉ số val, dòng dự đoán val). AUC val lạc quan vì chính val chọn epoch."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model.load_state_dict(copy.deepcopy(st["best"]))
    model.to(dev)
    z = predict(model, val, cfg, norm, workers, dev)
    y = [m["rop_binary"] for _, m in val]
    groups = [m["split_group"] for _, m in val]
    metrics = {"n": len(y), "pos": sum(y), "groups": len(set(groups)), "auc": auc(y, z), "auc_ci95": auc_ci(y, z, groups),
               "by_source": by(val, z, "source"), "by_device": by(val, z, "device")}
    p = 1 / (1 + np.exp(-z.astype(np.float64)))
    rows = [{"image_id": m["image_id"], "split_group": m["split_group"], "source": m["source"], "device": m["device"],
             "rop_binary": m["rop_binary"], "logit": float(a), "prob": float(b)} for (_, m), a, b in zip(val, z, p)]
    return metrics, rows
