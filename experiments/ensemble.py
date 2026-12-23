"""Kết hợp bốn CNN và hiệu chỉnh xác suất trên val (đề tài §6.7, §7.2). Chỉ cần numpy, chạy ngoài container.

Trọng số, nhiệt độ và ngưỡng đều khớp trên val, nên đo ngay trên val sẽ lạc quan. Ở đây dùng cross-fitting: chia val thành K phần
theo nhóm bệnh nhân, khớp trên K-1 phần, đo ở phần còn lại, lặp với nhiều cách chia. Epoch của từng CNN vẫn được chọn trên val,
phần lạc quan đó không khử được ở đây; số chính thức là test.
    python -m experiments.ensemble work/lake 27291fa33133 6298aa7a96ef 7d1266c7188f d057bbc6ed34   -> work/stats/ensemble/
"""
import csv
import glob
import itertools
import json
import os
import sys

import numpy as np

DV = "dv-20261222-3"
OUT = "work/stats/ensemble"
FOLDS, REPEATS, BOOT = 5, 20, 2000
SENS = 0.95                             # độ nhạy cần giữ khi tính % ảnh không cần đọc
BINS = 15                               # số khoảng của ECE


# Mọi điểm số giữ ở dạng logit: có CNN cho |logit| hàng chục, đổi sang xác suất rồi cắt ở 1e-7 làm nhiều ảnh thành đồng hạng.
def sigmoid(z):
    return np.exp(-np.logaddexp(0, -z))


def mix(z, w):
    """Logit của trung bình có trọng số các xác suất. `z` (n, m); `w` (m,) → (n,), hoặc (g, m) → (g, n)."""
    with np.errstate(divide="ignore"):
        lw = np.log(np.asarray(w, dtype=float))[..., None, :]
    return np.logaddexp.reduce(lw - np.logaddexp(0, -z), -1) - np.logaddexp.reduce(lw - np.logaddexp(0, z), -1)


def auc(y, p):
    """AUC-ROC theo hạng, đồng hạng tính nửa; nan nếu chỉ có một lớp."""
    pos = int(y.sum())
    if pos in (0, len(y)):
        return np.nan
    _, inv, cnt = np.unique(p, return_inverse=True, return_counts=True)
    rank = np.cumsum(cnt) - (cnt - 1) / 2
    return (rank[inv][y == 1].sum() - pos * (pos + 1) / 2) / (pos * (len(y) - pos))


def nll(y, z):
    return np.logaddexp(0, np.where(y == 1, -z, z)).mean(-1)


def ece(y, p, bins=BINS):
    """Sai số hiệu chỉnh kỳ vọng, các khoảng xác suất rộng bằng nhau."""
    b = np.minimum((p * bins).astype(int), bins - 1)
    return sum(abs(y[b == k].sum() - p[b == k].sum()) for k in range(bins)) / len(y)


def fit_scale(z, y, steps=60):
    """1/T làm NLL của sigmoid(z/T) nhỏ nhất. `z` là (n,) hoặc (m, n): m bài toán cùng lúc. NLL lồi theo 1/T nên chia đôi đạo hàm."""
    z = np.atleast_2d(z)
    lo, hi = np.full(len(z), 1e-3), np.full(len(z), 1e2)
    for _ in range(steps):
        mid = np.sqrt(lo * hi)
        up = ((sigmoid(z * mid[:, None]) - y) * z).mean(1) > 0
        lo, hi = np.where(up, lo, mid), np.where(up, mid, hi)
    return np.sqrt(lo * hi)


def fit_logistic(x, y, l2=1.0, steps=50):
    """Hồi quy logistic, phạt L2 trên hệ số (không phạt hệ số tự do), giải bằng Newton. Trả (hệ số tự do, hệ số...)."""
    x = np.column_stack([np.ones(len(x)), x])
    w, reg = np.zeros(x.shape[1]), np.diag([0.0] + [l2] * (x.shape[1] - 1))
    for _ in range(steps):
        p = sigmoid(x @ w)
        d = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + reg + 1e-9 * np.eye(len(w)), x.T @ (p - y) + reg @ w)
        w = w - d
        if np.abs(d).max() < 1e-8:
            break
    return w


def threshold(y, z, sens=SENS):
    """Ngưỡng cao nhất vẫn giữ độ nhạy ≥ sens: ảnh có logit < ngưỡng được bỏ qua, không cần bác sĩ đọc."""
    pos = np.sort(z[y == 1])
    return pos[int(np.floor((1 - sens) * len(pos) + 1e-9))]


def simplex(k, step=10):
    return np.array([w for w in itertools.product(range(step + 1), repeat=k) if sum(w) == step]) / step


# Mỗi cách: fit(Z, y) -> tham số, apply(tham số, Z) -> logit đã hiệu chỉnh. Z là logit (n ảnh, m mô hình).
def fit_weighted(z, y):
    grid = simplex(z.shape[1])
    q = mix(z, grid)
    a = fit_scale(q, y, 30)
    best = int(np.argmin(nll(y, q * a[:, None])))
    return {"weights": grid[best].tolist(), "T": float(1 / a[best])}


def fit_fixed(w):
    return lambda z, y: {"weights": list(w), "T": float(1 / fit_scale(mix(z, w), y)[0])}


def apply_weighted(s, z):
    return mix(z, s["weights"]) / s["T"]


def fit_stack(z, y):
    w = fit_logistic(sigmoid(z), y)
    return {"intercept": float(w[0]), "coef": w[1:].tolist()}


def apply_stack(s, z):
    return s["intercept"] + sigmoid(z) @ np.array(s["coef"])


def methods(names):
    m = len(names)
    out = {n: (fit_fixed(np.eye(m)[k].tolist()), apply_weighted) for k, n in enumerate(names)}
    out["trung bình"] = (fit_fixed([1 / m] * m), apply_weighted)
    out["có trọng số"] = (fit_weighted, apply_weighted)
    out["stacking"] = (fit_stack, apply_stack)
    return out


def folds(groups, source, y, k, rng):
    """Số phần của từng ảnh: cả nhóm ở một phần, rải đều theo nguồn × nhóm có ảnh dương."""
    g, inv = np.unique(groups, return_inverse=True)
    pos = np.bincount(inv, y) > 0
    src = np.empty(len(g), dtype=object)
    src[inv] = source
    fold, start = np.empty(len(g), dtype=int), 0
    for key in sorted(set(zip(src, pos)), key=lambda k: (not k[1], k[0])):     # nhóm dương trước, để chúng rải đều nhất
        i = rng.permutation([j for j in range(len(g)) if (src[j], pos[j]) == key])
        fold[i] = (np.arange(len(i)) + start) % k
        start += len(i)
    return fold[inv]


def cross_fit(z, y, groups, source, ways, k=FOLDS, repeats=REPEATS, seed=0):
    """(logit, ngưỡng) của từng ảnh khi ảnh đó không tham gia khớp: {cách: mảng (repeats, n)}."""
    out = {m: np.empty((repeats, len(y))) for m in ways}
    cut = {m: np.empty((repeats, len(y))) for m in ways}
    for r in range(repeats):
        fold = folds(groups, source, y, k, np.random.default_rng([seed, r]))
        for f in range(k):
            tr, te = fold != f, fold == f
            for m, (fit, apply) in ways.items():
                s = fit(z[tr], y[tr])
                out[m][r, te] = apply(s, z[te])
                cut[m][r, te] = threshold(y[tr], apply(s, z[tr]))
    return out, cut


def scores(y, z, cut):
    p, h, skip = sigmoid(z), z >= 0, z < cut
    tp = (h & (y == 1)).sum()
    return {"auc": auc(y, z), "sens": tp / (y == 1).sum(), "spec": (~h & (y == 0)).sum() / (y == 0).sum(),
            "f1": 2 * tp / (h.sum() + (y == 1).sum()), "ece": ece(y, p), "nll": nll(y, z), "brier": ((p - y) ** 2).mean(),
            "skip": skip.mean(), "skip_sens": 1 - skip[y == 1].mean()}


def draws(groups, n=BOOT, seed=0):
    """Chỉ số ảnh của n lần lấy mẫu lại theo nhóm."""
    _, inv = np.unique(groups, return_inverse=True)
    idx = [np.flatnonzero(inv == k) for k in range(inv.max() + 1)]
    rng = np.random.default_rng(seed)
    return [np.concatenate([idx[k] for k in rng.integers(0, len(idx), len(idx))]) for _ in range(n)]


def ci(v):
    return np.nanpercentile(v, [2.5, 97.5]).tolist()


def load(lake, runs):
    """Dự đoán val của các lần chạy, xếp cùng thứ tự ảnh; chặn trộn nhầm dữ liệu hoặc nhãn."""
    names, meta, cols, ref = [], [], [], None
    for run in runs:
        found = glob.glob(f"{lake}/landing/_colab/kind=checkpoint/dv={DV}/model=*/run={run}/metrics.json")
        if len(found) != 1:
            raise FileNotFoundError(f"run {run}: thấy {len(found)} metrics.json")
        with open(found[0], encoding="utf-8") as f:
            m = json.load(f)
        with open(os.path.join(os.path.dirname(found[0]), "val_probs.csv"), encoding="utf-8", newline="") as f:
            rows = sorted(csv.DictReader(f), key=lambda r: r["image_id"])
        key = [(r["image_id"], r["split_group"], r["source"], r["device"], r["rop_binary"]) for r in rows]
        if ref is None:
            ref, checksum = key, m["data_checksum"]
        if key != ref or m["data_checksum"] != checksum:
            raise ValueError(f"run {run} không cùng ảnh val hoặc cùng dữ liệu với run đầu")
        names.append(m["model"].split(".")[0])
        meta.append({k: m[k] for k in ("model", "run", "best_epoch", "best_pt_sha256")})
        cols.append([float(r["logit"]) for r in rows])
    if len(set(names)) != len(names):
        raise ValueError("một mô hình có hai lần chạy")
    _, groups, source, device, y = map(np.array, zip(*ref))
    return names, meta, checksum, np.array(cols).T, y.astype(int), groups, source, device


def main(lake, *runs):
    names, meta, checksum, z, y, groups, source, device = load(lake, runs)
    ways = methods(names)
    out, cut = cross_fit(z, y, groups, source, ways)
    boot = draws(groups)
    single = max(names, key=lambda n: auc(y, z[:, names.index(n)]))
    subsets = {"tất cả": np.ones(len(y), bool), **{f"nguồn {s}": source == s for s in sorted(set(source))},
               **{f"thiết bị {d or 'không rõ'}": device == d for d in sorted(set(device))}}
    table, sample = [], {m: [] for m in ways}
    for b, i in enumerate(boot):
        r = b % REPEATS                 # mỗi lần lấy mẫu lại dùng một cách chia, nên CI có cả dao động do cách chia (tham số không khớp lại)
        for m in ways:
            s = scores(y[i], out[m][r, i], cut[m][r, i])
            o = source[i] == "ostrava"
            s["auc_ostrava"] = auc(y[i][o], out[m][r, i][o])
            sample[m].append([s[k] for k in ("auc", "ece", "nll", "skip", "skip_sens", "auc_ostrava")])
    sample = {m: np.array(v) for m, v in sample.items()}
    for m in ways:
        for name, i in subsets.items():
            if min(y[i].sum(), (1 - y[i]).sum()) < 10:
                continue
            v = [scores(y[i], out[m][r, i], cut[m][r, i]) for r in range(REPEATS)]
            row = {"method": m, "subset": name, "n": int(i.sum()), "pos": int(y[i].sum()), **{k: float(np.mean([a[k] for a in v])) for k in v[0]}}
            if name == "tất cả":
                row.update({f"{k}_ci": ci(sample[m][:, c]) for c, k in enumerate(("auc", "ece", "nll", "skip", "skip_sens"))})
            table.append(row)
    raw = {n: {"ece": ece(y, sigmoid(q)), "nll": nll(y, q), "auc": auc(y, q)} for n, q in
           [*((n, z[:, k]) for k, n in enumerate(names)), ("trung bình", mix(z, [1 / len(names)] * len(names)))]}
    diff = {f"{a} - {b}": {k: [float(np.mean([scores(y, out[a][r], cut[a][r])[k] - scores(y, out[b][r], cut[b][r])[k] for r in range(REPEATS)])),
                               *ci(sample[a][:, c] - sample[b][:, c])] for c, k in ((0, "auc"), (2, "nll"))}
            | {"auc_ostrava_ci": ci(sample[a][:, 5] - sample[b][:, 5])}
            for a, b in (("trung bình", single), ("có trọng số", "trung bình"), ("stacking", "trung bình"))}
    final = {}
    for m, (fit, apply) in ways.items():
        s = fit(z, y)
        final[m] = {**s, "threshold_sens95": float(sigmoid(threshold(y, apply(s, z))))}
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/ensemble.json", "w", encoding="utf-8") as f:
        json.dump({"data_version": DV, "data_checksum": checksum, "members": meta, "folds": FOLDS, "repeats": REPEATS, "boot": BOOT,
                   "uncalibrated": raw, "table": table, "diff": diff, "final": final}, f, ensure_ascii=False, indent=1)
    show = ("auc", "sens", "spec", "f1", "ece", "nll", "brier", "skip", "skip_sens")
    for r in table:
        print(f"{r['method']:22}{r['subset']:32}{r['n']:5}{r['pos']:5}", *[f"{k}={r[k]:.3f}" for k in show])
        if "auc_ci" in r:
            print(" " * 27, *[f"{k}={r[k][0]:.3f}..{r[k][1]:.3f}" for k in r if k.endswith("_ci")])
    for name, d in (("chưa hiệu chỉnh", raw), ("hiệu", diff), ("khớp trên cả val", final)):
        print(name)
        for k, v in d.items():
            print("  ", k, json.dumps(v, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
