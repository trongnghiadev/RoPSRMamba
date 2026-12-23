"""Xác suất out-of-fold cho ảnh train: mỗi ảnh được chấm bởi mô hình chưa từng thấy nhóm bệnh nhân của nó (đề tài §6.12).

Chia train thành K phần theo `split_group`, huấn luyện trên K-1 phần bằng `train_cnn.fit`, chấm phần còn lại. Epoch chọn trên val,
không trên phần được chấm: chọn trên chính phần đó sẽ kéo mô hình về phía nhãn đang cần kiểm tra.
Notebook `train_oof.ipynb` nhúng nguyên tệp này; sửa ở đây rồi chạy `python colab/make_oof_nb.py`.
"""
import hashlib
import time

import numpy as np
import torch

import train_cnn as tcnn

SPLIT_VERSION = 1                       # tăng khi đổi `assign`, để không trộn phần cũ với phần mới


def assign(rows, k, seed=0):
    """Số phần (0..k-1) của từng ảnh. Cả nhóm bệnh nhân ở một phần; nhóm có ảnh dương rải đều theo nguồn. Không phụ thuộc thứ tự ảnh."""
    pos, src = {}, {}
    for _, m in rows:
        g = m["split_group"]
        pos[g] = pos.get(g, False) or m["rop_binary"] == 1
        src[g] = min(src.get(g, m["source"]), m["source"])
    rng, fold, start = np.random.default_rng(seed), {}, 0
    for key in sorted({(not pos[g], src[g]) for g in pos}):
        names = sorted(g for g in pos if (not pos[g], src[g]) == key)
        for i, j in enumerate(rng.permutation(len(names))):
            fold[names[j]] = (start + i) % k
        start += len(names)
    return np.array([fold[m["split_group"]] for _, m in rows])


class Checkpoint:
    """Một tệp checkpoint dùng chung cho mọi phần của một mô hình, ghi tối đa một lần mỗi `every` giây: 20 lần huấn luyện mà ghi sau
    mỗi epoch thì Drive nhận hàng chục GB. Đầu tệp là số phần (1 byte) và SHA256 của
    nội dung: tệp của phần khác hoặc chép dở thì bỏ qua, huấn luyện lại phần đó từ đầu. Mất phiên thì mất tối đa khoảng
    `every` giây cộng một epoch."""
    def __init__(self, get, put, fold, every=600, clock=time.monotonic):
        self.get, self.put, self.fold, self.every, self.clock = get, put, fold, every, clock
        self.last = clock()

    def load(self):
        b = self.get()
        return b[33:] if b and b[0] == self.fold and b[1:33] == hashlib.sha256(b[33:]).digest() else None

    def save(self, b):
        if self.clock() - self.last >= self.every:
            self.put(bytes([self.fold]) + hashlib.sha256(b).digest() + b)
            self.last = self.clock()


def run_fold(model, rows, val, fold, f, cfg, norm, ckpt, workers=2, log=print):
    """Huấn luyện không có phần `f`, chấm phần `f`. Trả (trạng thái huấn luyện, chỉ số, dòng dự đoán)."""
    train, held = ([r for r, k in zip(rows, fold) if (k == f) == inside] for inside in (False, True))
    if {m["split_group"] for _, m in train} & {m["split_group"] for _, m in held}:
        raise ValueError(f"phần {f}: có nhóm bệnh nhân nằm ở cả hai phía")
    st = tcnn.fit(model, train, val, cfg, norm, ckpt.load, ckpt.save, workers, log)
    model.load_state_dict(st["best"])
    z = tcnn.predict(model, held, cfg, norm, workers, "cuda" if torch.cuda.is_available() else "cpu")
    if not np.isfinite(z).all():
        raise FloatingPointError(f"phần {f}: logit không hữu hạn")
    out = [{"image_id": m["image_id"], "split_group": m["split_group"], "source": m["source"], "device": m["device"], "fold": int(f),
            "rop_binary": m["rop_binary"], "logit": float(v)} for (_, m), v in zip(held, z)]
    info = {"fold": int(f), "n_train": len(train), "n": len(held), "pos": sum(m["rop_binary"] for _, m in held),
            "auc": tcnn.auc([m["rop_binary"] for _, m in held], z), "epochs_run": st["epoch"], "best_epoch": st["best_epoch"],
            "best_val_auc": st["best_auc"], "history": st["history"]}
    return st, info, out


def check_complete(rows, preds):
    """Mỗi ảnh train có đúng một dự đoán, đúng nhãn."""
    want = {m["image_id"]: m["rop_binary"] for _, m in rows}
    got = {r["image_id"]: r["rop_binary"] for r in preds}
    if len(preds) != len(want) or got != want:
        raise ValueError(f"cần {len(want)} ảnh, có {len(preds)} dòng của {len(got)} ảnh, hoặc nhãn khác")
