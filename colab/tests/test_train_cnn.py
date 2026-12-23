"""Huấn luyện: chạy tiếp sau khi mất phiên phải giống chạy liền, AUC đúng, chặn rò rỉ. Cần torch (CPU đủ)."""
import io
import json
import os
import sys
import tarfile
from collections import Counter

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import train_cnn as t  # noqa: E402

NORM = ((0.5,) * 3, (0.25,) * 3)
CFG = {**t.DEFAULTS, "size": 16, "batch": 8, "epochs": 4, "lr": 1e-2}


def rows(split, n, seed):
    """Ảnh dương sáng hơn ảnh âm: học được trong vài bước."""
    rng, out = np.random.default_rng(seed), []
    for i in range(n):
        y, buf = i % 2, io.BytesIO()
        Image.fromarray((rng.integers(0, 120, (16, 16, 3)) + 60 * y).astype(np.uint8)).save(buf, "PNG")
        out.append((buf.getvalue(), {"image_id": f"{split}{i}", "split": split, "split_group": f"{split}g{i // 2}", "rop_binary": y,
                                     "source": "a" if i < n - 6 else "b", "device": None}))
    return out


TRAIN, VAL = rows("train", 42, 0), rows("val", 30, 1)


def net():
    torch.manual_seed(0)
    return torch.nn.Sequential(torch.nn.Conv2d(3, 4, 3), torch.nn.BatchNorm2d(4), torch.nn.ReLU(), torch.nn.AdaptiveAvgPool2d(1),
                               torch.nn.Flatten(), torch.nn.Dropout(0.2), torch.nn.Linear(4, 1))


class Store:
    data = None

    def load(self):
        return self.data

    def save(self, b):
        self.data = b


def fit(store, cfg=CFG, **k):
    return t.fit(net(), TRAIN, VAL, cfg, NORM, store.load, store.save, workers=0, log=lambda s: None, **k)


def strip(h):
    return [{k: v for k, v in r.items() if k != "seconds"} for r in h]


def test_resume_equals_uninterrupted():
    a, b = Store(), Store()
    full = fit(a)
    for e in (1, 3):                              # phiên bị ngắt sau epoch 1 và epoch 3
        fit(b, stop_after=e)
    part = fit(b)
    assert strip(part["history"]) == strip(full["history"]) and [r["epoch"] for r in part["history"]] == [1, 2, 3, 4]
    assert part["best_epoch"] == full["best_epoch"]
    assert all(torch.equal(part["best"][k], full["best"][k]) for k in full["best"])
    before = b.data
    assert strip(fit(b)["history"]) == strip(full["history"]) and b.data is before        # đã đủ epoch: không huấn luyện thêm


def test_learns_and_evaluate_uses_best():
    st = fit(Store())
    model = net()
    m, p = t.evaluate(model, st, VAL, CFG, NORM, workers=0)
    assert m["auc"] == pytest.approx(st["best_auc"]) == max(r["val_auc"] for r in st["history"]) and m["auc"] > 0.9
    assert m["auc_ci95"][0] <= m["auc"] <= m["auc_ci95"][1]
    assert m["by_source"]["b"] == {"n": 6, "pos": 3, "auc": None} and m["by_source"]["a"]["auc"] is not None
    assert m["by_device"]["không rõ"]["n"] == 30
    assert [r["image_id"] for r in p] == [x["image_id"] for _, x in VAL]
    assert t.auc([r["rop_binary"] for r in p], [r["prob"] for r in p]) == pytest.approx(m["auc"])


def test_early_stop(monkeypatch):
    y = np.array([m["rop_binary"] for _, m in VAL], dtype=np.float32)
    logits = iter([1 - y, y, *[1 - y] * 20])                               # AUC val: 0, 1, rồi 0 mãi
    monkeypatch.setattr(t, "predict", lambda *a: next(logits))
    st = fit(Store(), {**CFG, "epochs": 9, "patience": 3})
    assert (st["best_epoch"], st["epoch"], st["best_auc"]) == (2, 5, 1.0)


def test_nan_keeps_last_checkpoint():
    s = Store()
    fit(s, stop_after=1)
    before = s.data
    bad = net()
    bad.forward = lambda x: torch.full((len(x), 1), float("nan")) * next(bad.parameters()).sum()
    with pytest.raises(FloatingPointError):
        t.fit(bad, TRAIN, VAL, CFG, NORM, s.load, s.save, workers=0, log=lambda m: None)
    assert s.data is before


def test_auc():
    rng = np.random.default_rng(0)
    y, p = rng.integers(0, 2, 200), rng.integers(0, 20, 200)               # nhiều giá trị trùng
    d = p[y == 1][:, None] - p[y == 0][None]
    assert t.auc(y, p) == pytest.approx(((d > 0) + 0.5 * (d == 0)).mean())
    assert t.auc([0, 1], [0.1, 0.9]) == 1.0 and t.auc([1, 1], [0.1, 0.9]) is None


def test_ci_resamples_groups():
    y, p = np.tile([0, 1], 50), np.random.default_rng(0).random(100)
    lo, hi = t.auc_ci(y, p, np.arange(100))
    lo2, hi2 = t.auc_ci(np.repeat(y, 10), np.repeat(p, 10), np.repeat(np.arange(100), 10))
    assert (lo2, hi2) == pytest.approx((lo, hi), abs=0.02)                  # chép mỗi ảnh 10 lần không làm CI hẹp lại


def test_leak_is_blocked():
    leaked = [(d, {**m, "split": "train"}) for d, m in VAL[:1]]
    with pytest.raises(ValueError, match="image_id"):
        t.check_splits(TRAIN + leaked, VAL)
    with pytest.raises(ValueError, match="split_group"):
        t.check_splits(TRAIN + [(d, {**m, "image_id": "x"}) for d, m in leaked], VAL)
    with pytest.raises(ValueError, match="test"):
        t.check_splits(TRAIN, [(d, {**m, "split": "test"}) for d, m in VAL])


def test_augment():
    x = torch.rand(8, 3, 16, 16)
    a, b = (t.augment(x, torch.Generator().manual_seed(1), CFG) for _ in range(2))
    assert torch.equal(a, b) and a.shape == x.shape and not torch.equal(a, x)
    still = t.augment(x, torch.Generator().manual_seed(1), {**CFG, "rotate": 0, "jitter": 0})
    ways = [x, x.flip(3), x.flip(2), x.flip(2, 3)]                          # không xoay, không đổi màu: chỉ còn lật
    assert all(any(torch.allclose(still[i], w[i], atol=1e-4) for w in ways) for i in range(8))
    white = t.augment(torch.ones(4, 3, 32, 32), torch.Generator().manual_seed(0), {**CFG, "jitter": 0})
    assert white[:, :, 12:20, 12:20].min() > 0.99


def test_flip_rotate_keeps_shape():
    a = torch.tensor([0.0, 0.26, -0.26, 0.1] * 4)
    fx, fy = torch.tensor([1.0, 1, -1, -1]).repeat_interleave(4), torch.tensor([1.0, -1, 1, -1]).repeat_interleave(4)
    m = t.flip_rotate(a, fx, fy)[:, :, :2]
    assert torch.allclose(m @ m.transpose(1, 2), torch.eye(2).expand(16, 2, 2), atol=1e-6)      # trực giao: không co giãn, không xiên
    assert torch.allclose(torch.det(m), fx * fy, atol=1e-6)


def test_augment_keeps_disc_round():
    g = torch.arange(65) - 32.0
    disc = ((g[:, None] ** 2 + g[None] ** 2) < 20 ** 2).float().expand(32, 3, 65, 65)
    out = t.augment(disc, torch.Generator().manual_seed(3), {**CFG, "jitter": 0})
    assert (out - disc).abs().mean() < 0.02                                 # đĩa tròn ở tâm: xoay, lật kiểu gì cũng như cũ


def test_predict_is_eval_mode():
    model = net().train()
    before = {k: v.clone() for k, v in model.state_dict().items()}
    a, b = (t.predict(model.train(), VAL, CFG, NORM, 0, "cpu") for _ in range(2))
    assert (a == b).all() and all(torch.equal(v, before[k]) for k, v in model.state_dict().items())


def test_fit_augments_then_normalizes(monkeypatch):
    seen = []
    monkeypatch.setattr(t, "augment", lambda x, gen, cfg: torch.full_like(x, 0.75))
    model = net()
    model.register_forward_pre_hook(lambda m, a: seen.append(a[0].clone()) if m.training else None)
    s = Store()
    t.fit(model, TRAIN, VAL, CFG, NORM, s.load, s.save, workers=0, log=lambda m: None, stop_after=1)
    assert len(seen) == len(TRAIN) // CFG["batch"] and all((x == 1).all() for x in seen)         # (0,75 − 0,5) / 0,25


@pytest.mark.parametrize("how", ["lr", "clip"])
def test_fit_uses_schedule_and_clip(monkeypatch, how):
    """LR lịch trả 0, hoặc ngưỡng cắt gradient 0, thì trọng số phải đứng yên."""
    cfg = {**CFG, "weight_decay": 0.0}
    if how == "lr":
        monkeypatch.setattr(t, "lr_at", lambda *a: 0.0)
    else:
        cfg["clip"] = 0.0
    model, start = net(), net()
    s = Store()
    t.fit(model, TRAIN, VAL, cfg, NORM, s.load, s.save, workers=0, log=lambda m: None, stop_after=1)
    assert all(torch.equal(a, b) for a, b in zip(model.parameters(), start.parameters()))


def test_schedule_steps_continue_after_resume(monkeypatch):
    steps, s = [], Store()
    monkeypatch.setattr(t, "lr_at", lambda step, n, cfg: steps.append(step) or 1e-3)
    fit(s, {**CFG, "epochs": 3, "patience": 9}, stop_after=1)
    fit(s, {**CFG, "epochs": 3, "patience": 9})
    assert steps == list(range(3 * (len(TRAIN) // CFG["batch"])))


def patients():
    """Nguồn a: bệnh nhân p0 có 90 ảnh dương, p1 có 10; 100 ảnh âm chia đều 10 bệnh nhân. Nguồn b: 20 ảnh dương, 4 bệnh nhân.
    p0 có thêm 40 ảnh âm: số ảnh phải đếm trong từng ô, không đếm cả nhóm."""
    spec = [("a", 1, "p0")] * 90 + [("a", 1, "p1")] * 10 + [("a", 0, f"n{i % 10}") for i in range(100)] + [("b", 1, f"q{i % 4}") for i in range(20)] + [("a", 0, "p0")] * 40
    return [(b"", {"source": s, "rop_binary": y, "split_group": g}) for s, y, g in spec]


@pytest.mark.parametrize("balance", [0.0, 0.5, 1.0])
def test_balance_keeps_source_and_label_mix(balance):
    r = patients()
    w = t.sample_weights(r, balance)
    cell = [(m["source"], m["rop_binary"]) for _, m in r]
    for c, n in Counter(cell).items():
        assert sum(v for v, k in zip(w, cell) if k == c) == pytest.approx(n)
    share = sum(w[:90]) / sum(w[:100])                                      # phần của p0 trong ảnh dương nguồn a
    assert share == pytest.approx({0.0: 0.9, 0.5: 0.75, 1.0: 0.5}[balance])


def test_epoch_order_follows_weights():
    r = patients()
    gen = torch.Generator().manual_seed(0)
    w, total = t.sample_weights(r, 0.5), np.zeros(len(r))
    for _ in range(400):
        c = np.bincount(t.epoch_order(r, 0.5, gen), minlength=len(r))
        assert c.sum() == len(r) and (c >= np.floor(w - 1e-9)).all() and (c <= np.ceil(w + 1e-9)).all()
        total += c
    assert abs(total / 400 - w).max() < 0.12


def test_epoch_order_without_balance_is_permutation():
    r = patients()
    a, b = (t.epoch_order(r, 0.0, torch.Generator().manual_seed(1)) for _ in range(2))
    assert sorted(a) == list(range(len(r))) and (a == b).all()
    x, y = (t.epoch_order(r, 0.5, torch.Generator().manual_seed(k)) for k in (1, 2))
    assert not (x == y).all()                                              # đổi theo seed
    z = t.epoch_order(r, 1.0, torch.Generator().manual_seed(1))             # ảnh của p1 lặp 5 lần
    assert (z[1:] == z[:-1]).sum() < 10                                     # các bản lặp phải nằm rải rác


def test_fit_trains_on_epoch_order(monkeypatch):
    made, used, order, batches = [], [], t.epoch_order, t.batches

    def spy_order(rows, balance, gen):
        assert balance == 0.7
        made.append(order(rows, balance, gen))
        return made[-1]

    def spy_batches(rows, cfg, workers, order=None, drop_last=False):
        if drop_last:
            used.append(order)
        return batches(rows, cfg, workers, order, drop_last)

    monkeypatch.setattr(t, "epoch_order", spy_order)
    monkeypatch.setattr(t, "batches", spy_batches)
    fit(Store(), {**CFG, "balance": 0.7}, stop_after=2)
    assert len(used) == 2 and all(u is m for u, m in zip(used, made))
    assert not (used[0] == used[1]).all()                                   # mỗi epoch một thứ tự khác


def test_fit_refuses_leak():
    s = Store()
    leak = TRAIN + [(d, {**m, "split": "train"}) for d, m in VAL[:1]]
    with pytest.raises(ValueError, match="cả train và val"):
        t.fit(net(), leak, VAL, CFG, NORM, s.load, s.save, workers=0, log=lambda m: None)


def test_broken_checkpoint_message():
    s = Store()
    fit(s, stop_after=1)
    s.data = s.data[:len(s.data) // 2]
    with pytest.raises(RuntimeError, match="last.pt hỏng"):
        fit(s)


def test_lr_schedule():
    lr = [t.lr_at(s, 10, CFG) for s in range(40)]
    assert lr[0] == pytest.approx(CFG["lr"] / 10) and max(lr) == pytest.approx(CFG["lr"]) and lr[10:] == sorted(lr[10:], reverse=True)
    assert 0 < lr[-1] < CFG["lr"] * 0.01


def test_read_tar(tmp_path):
    def write(members):
        p = tmp_path / "s.tar"
        with tarfile.open(p, "w") as f:
            for name, b in members:
                ti = tarfile.TarInfo(name)
                ti.size = len(b)
                f.addfile(ti, io.BytesIO(b))
        return str(p)
    png, meta = TRAIN[0]
    ok = [("train0.png", png), ("train0.json", json.dumps(meta).encode())]
    assert t.read_tar(write(ok)) == [(png, meta)]
    for bad in (ok[:1], ok[1:], [ok[0], ("train0.json", json.dumps({**meta, "rop_binary": None}).encode())]):
        with pytest.raises(ValueError):
            t.read_tar(write(bad))


def test_run_id(monkeypatch):
    base = t.run_id("m", CFG, "c")
    assert base == t.run_id("m", dict(reversed(CFG.items())), "c")
    assert len({base, t.run_id("m2", CFG, "c"), t.run_id("m", {**CFG, "lr": 1}, "c"), t.run_id("m", CFG, "d")}) == 4
    monkeypatch.setattr(t, "CODE_VERSION", t.CODE_VERSION + 1)
    assert t.run_id("m", CFG, "c") != base


def test_run_id_without_balance_reuses_old_runs():
    # mã của các lần chạy thật trên T4; tăng CODE_VERSION thì chúng hết dùng lại được, khi đó cập nhật các mã này
    checksum = "cf09ad7f90c43fee8309a40522ede2fdb31602a0f41bb4fc648a2dd5eb7f1011"
    assert t.run_id("densenet121.ra_in1k", t.DEFAULTS, checksum) == "d057bbc6ed34"
    assert t.run_id("efficientnet_b0.ra_in1k", t.DEFAULTS, checksum) == "7d1266c7188f"
    assert t.run_id("densenet121.ra_in1k", {**t.DEFAULTS, "balance": 0.5}, checksum) == "59c3d308ae1a"


def test_notebook_up_to_date():
    here = os.path.dirname(t.__file__)
    with open(os.path.join(here, "train_cnn.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]).rstrip("\n") for c in json.load(f)["cells"]]
    with open(t.__file__, encoding="utf-8") as f:
        assert "%%writefile train_cnn.py\n" + f.read().rstrip("\n") in cells
