"""E14, phần so sánh (mô phỏng cục bộ): PSI với KS và MMD; báo trực tuyến theo cửa sổ với kiểm một lần cuối ngày như J9.

Cách phát lại giống `e14_online_drift.py`: luồng là lượt khám val/test lấy có hoàn lại, tham chiếu là ảnh train của chính nguồn đó, ngưỡng
hiệu chỉnh trên hai nửa bệnh nhân train để khoảng 5 % lần phát lại 1.000 ảnh không sự cố bị báo.
- psi: độ sáng, độ nét, cỡ ảnh (spark/drift/online.py), ngưỡng hiệu chỉnh không thấp hơn 0,2. ks: D hai mẫu của độ sáng, độ nét, bề rộng.
- mmd_qc: MMD² không chệch, kernel RBF, trên bốn số đo chuẩn hóa theo train (độ nét, rộng, cao lấy log). mmd_emb: trên embedding của
  J4 trừ trung bình train của nguồn. Độ rộng kernel là trung vị khoảng cách giữa ảnh train.
- Ngưỡng quy ước: PSI 0,2; KS p < 0,01; MMD phân vị 99 khi tách ngẫu nhiên một cửa sổ khỏi train, phần còn lại
  làm tham chiếu (thay cho hoán vị của J9).
- Trực tuyến: cửa sổ 100 ảnh, báo khi hai cửa sổ liền nhau vượt ngưỡng. Cuối ngày: gom mọi ảnh trong ngày (50, 100 hoặc 200 ảnh), báo ngay
  khi PSI hoặc KS của một ngày vượt ngưỡng. Chỉ phỏng theo luật báo một lần của J9; J9 thật so với train của mọi nguồn, dùng sáu số đo QC
  dạng số cộng MMD trên embedding (ảnh làm hỏng không có embedding), ngưỡng cố định.
- Hai đối chứng ở cửa sổ 100: "ks, cỡ ảnh hạng mục" (KS cho độ sáng, độ nét; PSI cho cỡ ảnh) và "psi + ks, hai lần liền" (khác cuối ngày
  100 ảnh đúng ở luật hai lần liền).
    python3 -m experiments.e14_compare prepare        (sau e14_online_drift prepare)
    python3 -m experiments.e14_compare run
"""
import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from experiments.e14_online_drift import FLOOR, NAMES, OUT, RESOLUTION, binned, load, pick, replay, windows
from spark.drift.metrics import P_ALERT, PSI_ALERT, _sqdist, ks
from spark.drift.online import FEATURES, build_reference

KS_FEATURES = ("brightness", "blur_lapvar", "width")
ONLINE = 100
DAYS = (50, 100, 200)
METHODS = ("psi", "ks", "mmd_qc", "mmd_emb")
N = 1000


def prepare():
    from pyspark.sql import SparkSession, functions as F

    from spark.common.embeddings import EMB_BACKBONE, EMB_PV
    s = SparkSession.builder.appName("e14").getOrCreate()
    s.sparkContext.setLogLevel("ERROR")
    e = (s.table("local.silver.embeddings").where((F.col("backbone_version") == EMB_BACKBONE) & (F.col("preprocess_version") == EMB_PV))
         .select("image_id", "vec").toPandas())
    s.stop()
    np.savez(f"{OUT}/emb.npz", ids=e.image_id.values.astype(str), vec=np.stack(e.vec.values).astype(np.float32))
    print(len(e), "embedding")


def gram(x, train):
    """Kernel RBF giữa mọi cặp ảnh."""
    d2 = _sqdist(x, x)
    r = d2[np.ix_(train, train)]
    return np.exp(-d2 / np.median(r[np.triu_indices(len(train), 1)]), dtype=np.float32)


class Stats:
    """Chỉ số của từng cửa sổ so với tập tham chiếu `ref` (chỉ số dòng trong `u`)."""

    def __init__(self, u, grams, ref):
        self.u, self.grams, self.ref = u, grams, ref
        self.hist = build_reference(u.iloc[ref])
        self.bins = binned(self.hist, u)
        self.cdf = {}
        for f in KS_FEATURES:
            x, s = u[f].values, np.sort(u[f].values[ref])
            self.cdf[f] = x, np.searchsorted(s, x, side="left") / len(s), np.searchsorted(s, x, side="right") / len(s)
        self.kref = {k: g[:, ref].mean(1) for k, g in grams.items()}
        n = len(ref)
        self.self_ref = {k: (v[ref].sum() * n - n) / (n * (n - 1)) for k, v in self.kref.items()}

    def __call__(self, idx, w, methods=METHODS):
        """→ {(phương pháp, đặc trưng): dãy giá trị theo cửa sổ}."""
        m = len(idx) // w
        x, out = idx[:m * w].reshape(m, w), {}
        if "psi" in methods:
            out.update({("psi", f): v for f, v in windows(self.hist, self.bins, idx, w).items()})
        if "ks" in methods:
            for f, (v, left, right) in self.cdf.items():
                d = np.empty(m)
                for j, i in enumerate(x):
                    a, s = v[i], np.sort(v[i])
                    d[j] = max(np.abs(np.searchsorted(s, a, side="right") / w - right[i]).max(),
                               np.abs(np.searchsorted(s, a, side="left") / w - left[i]).max())
                out["ks", f] = d
        for k, g in self.grams.items():
            if k in methods:
                kxx = np.array([g[np.ix_(i, i)].sum() for i in x])
                out[k, "tất cả"] = (kxx - w) / (w * (w - 1)) + self.self_ref[k] - 2 * self.kref[k][x].mean(1)
        return out


def over(s, thr, streak):
    """Cửa sổ nào báo khi cùng một chỉ số vượt ngưỡng ở `streak` (1 hoặc 2) cửa sổ liền nhau."""
    hit = np.zeros(len(next(iter(s.values()))), bool)
    for k, t in thr.items():
        o = s[k] > t
        if streak == 2:
            hit[1:] |= o[1:] & o[:-1]
        else:
            hit |= o
    return hit


def fit(peaks, keys):
    """Ngưỡng từng chỉ số sao cho cả nhóm `keys` báo ở không quá 5 % lần."""
    p = np.array([[row[k] for k in keys] for row in peaks])
    for q in np.arange(0.95, 1.0001, 0.0025):
        t = np.quantile(p, min(q, 1), axis=0)
        if (p > t).any(1).mean() <= 0.05:
            break
    return {k: max(float(v), FLOOR) if k[0] == "psi" else float(v) for k, v in zip(keys, t)}


def ks_limit(n, w):
    """D nhỏ nhất có p < P_ALERT, tìm trên lưới D = i/w với tham chiếu n ảnh."""
    ref = np.arange(n) / n
    for i in range(1, w + 1):
        d, p = ks(ref, np.arange(w) / w + i / w)
        if p < P_ALERT:
            return d - 1e-9
    return 1.0


def null_mmd(rng, g, w, reps=1000):
    """MMD² của cửa sổ w ảnh lấy ngẫu nhiên từ tập có kernel g, so với các ảnh còn lại (không ảnh nào ở cả hai bên)."""
    n, rows, total, out = len(g), g.sum(1, dtype=float), g.sum(dtype=float), []
    for _ in range(reps):
        a = rng.choice(n, w, replace=False)
        aa = g[np.ix_(a, a)].sum(dtype=float)
        ab = rows[a].sum() - aa
        bb, k = total - 2 * ab - aa, n - w
        out.append((aa - w) / (w * (w - 1)) + (bb - k) / (k * (k - 1)) - 2 * ab / (w * k))
    return np.array(out)


def plans():
    """(tên, cỡ cửa sổ, số cửa sổ liền nhau, các chỉ số)."""
    p, k = [("psi", f) for f in FEATURES], [("ks", f) for f in KS_FEATURES]
    sets = {"psi": p, "ks": k, "ks, cỡ ảnh hạng mục": [*k[:2], ("psi", RESOLUTION)], "psi + ks, hai lần liền": p + k,
            "mmd_qc": [("mmd_qc", "tất cả")], "mmd_emb": [("mmd_emb", "tất cả")]}
    return [(f"trực tuyến, {n}", ONLINE, 2, s) for n, s in sets.items()] + [(f"cuối ngày, {v} ảnh/ngày", v, 1, p + k) for v in DAYS]


def universe(name):
    """Mọi ảnh cần cho một nguồn trong một bảng → (bảng, embedding hoặc NaN, train, luồng bình thường, {sự cố: luồng})."""
    d, train, live = load()
    z = np.load(f"{OUT}/emb.npz")
    where = pd.Series(np.arange(len(z["ids"])), z["ids"])
    parts = {"train": pick(train, *NAMES[name]), "live": pick(live, *NAMES[name])}
    neo = d[(d.source == "hvdropdb") & (d.device == "Forus 3nethra Neo")]
    if name == "Ostrava RetCam 3":
        parts["đổi sang Phoenix ICON"], parts["đổi sang Forus Neo"] = pick(live, "ostrava", "Phoenix ICON"), neo
        bad = pd.read_parquet(f"{OUT}/damaged.parquet")
        for kind, label in (("dark50", "tối 50 %"), ("dark20", "tối 20 %"), ("blur2", "mờ sigma 2"), ("blur05", "mờ sigma 0,5")):
            x, y = bad[bad.kind == kind].set_index("image_id"), parts["live"].copy()
            for f in ("brightness", "blur_lapvar"):
                y[f] = x[f].reindex(y.image_id).values
            parts[label] = y
    if name == "Ostrava Phoenix ICON":
        parts["đổi sang RetCam 3"], parts["đổi sang Forus Neo"] = pick(live, "ostrava", "Clarity RetCam 3"), neo
    u = pd.concat(parts, names=["part"]).reset_index(level=0).reset_index(drop=True)
    vec = z["vec"][where.reindex(u.image_id).values.astype(int)]
    damaged = u.part.str.startswith(("tối", "mờ")).values
    at = {}
    for p in parts:
        i = np.flatnonzero(u.part == p)
        at[p] = {"rows": i, "visits": [i[v] for v in u.iloc[i].reset_index(drop=True).groupby("case_id").indices.values()]}
    return u, vec, damaged, at


def grams_of(u, vec, damaged, train):
    q = np.column_stack([u.brightness, np.log1p(u.blur_lapvar), np.log(u.width), np.log(u.height)])
    mu, sd = q[train].mean(0), np.maximum(q[train].std(0), [1e-9, 1e-9, 0.1, 0.1])        # một cỡ ảnh thì độ lệch chuẩn bằng 0
    v = vec - vec[train].mean(0)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    out = {"mmd_qc": gram(((q - mu) / sd).astype(np.float32), train)}
    ok = np.flatnonzero(~damaged)
    e = np.full((len(u), len(u)), np.nan, np.float32) if damaged.any() else None
    g = gram(v[ok], np.searchsorted(ok, train))
    if e is None:
        out["mmd_emb"] = g
    else:
        e[np.ix_(ok, ok)] = g
        out["mmd_emb"] = e
    return out


def cell(args):
    """Một nguồn, một seed → các dòng kết quả (báo nhầm, độ trễ từng lần)."""
    name, seed, splits, reps, quiet_reps, late_reps = args
    rng = np.random.default_rng(seed)
    u, vec, damaged, at = universe(name)
    train = at["train"]["rows"]
    grams = grams_of(u, vec, damaged, train)
    todo = plans()
    sizes = {w: tuple(dict.fromkeys(k[0] for _, v, _, keys in todo if v == w for k in keys)) for w in (ONLINE, *DAYS)}
    # hiệu chỉnh trên hai nửa bệnh nhân train
    n = len(train)                                             # train đứng đầu bảng nên cắt được n dòng đầu
    only_train, gt = u.iloc[:n], {k: g[:n, :n].copy() for k, g in grams.items()}
    pats, peaks = u.patient_key.iloc[train].unique(), {p[0]: [] for p in todo}
    for _ in range(splits):
        side = u.patient_key.iloc[train].isin(set(rng.permutation(pats)[:len(pats) // 2])).values
        st, rest = Stats(only_train, gt, train[side]), train[~side]
        g = {"visits": [rest[v] for v in u.iloc[rest].reset_index(drop=True).groupby("case_id").indices.values()]}
        for _ in range(reps):
            i = replay(rng, g, N)
            s = {w: st(i, w, ms) for w, ms in sizes.items()}
            for p, w, streak, keys in todo:
                peaks[p].append({k: (np.minimum(s[w][k][1:], s[w][k][:-1]) if streak == 2 else s[w][k]).max() for k in keys})
    st = Stats(u, grams, train)
    thr = {}
    for p, w, _, keys in todo:
        thr[p, "hiệu chỉnh"] = fit(peaks[p], keys)
        thr[p, "quy ước"] = {k: PSI_ALERT if k[0] == "psi" else ks_limit(n, w) if k[0] == "ks"
                             else float(np.quantile(null_mmd(rng, gt[k[0]], w), 1 - P_ALERT)) for k in keys}
    rows = []
    for _ in range(quiet_reps):
        i = replay(rng, at["live"], N)
        s = {w: st(i, w, ms) for w, ms in sizes.items()}
        rows += [(name, seed, "không", p, how, float(over(s[w], thr[p, how], streak).any()))
                 for p, w, streak, _ in todo for how in ("quy ước", "hiệu chỉnh")]
    for inc in [k for k in at if k not in ("train", "live")]:
        hurt = inc.startswith(("tối", "mờ"))
        for _ in range(late_reps):
            tail = replay(rng, at[inc], N)
            for w, ms in sizes.items():
                before = 600 + int(rng.integers(w))
                i = np.concatenate([replay(rng, at["live"], before), tail])
                s = st(i, w, [m for m in ms if not (hurt and m == "mmd_emb")])
                for p, v, streak, need in todo:
                    if v != w or hurt and need[0][0] == "mmd_emb":
                        continue
                    end = (np.flatnonzero(over(s, thr[p, "hiệu chỉnh"], streak)) + 1) * w - before
                    end = end[end > 0]
                    rows.append((name, seed, inc, p, "hiệu chỉnh", float(end[0]) if len(end) else np.inf))
    return rows


def run(seeds=5, splits=200, reps=5, quiet_reps=400, late_reps=200, workers=6):
    tasks = [(name, s, splits, reps, quiet_reps, late_reps) for s in range(seeds) for name in NAMES]
    with ProcessPoolExecutor(workers) as ex:
        r = pd.DataFrame([x for rows in ex.map(cell, tasks) for x in rows], columns=["nguồn", "seed", "sự cố", "cách", "ngưỡng", "v"])
    q = r[r["sự cố"] == "không"].groupby(["nguồn", "cách", "ngưỡng", "seed"], sort=False).v.mean().groupby(level=[0, 1, 2], sort=False)
    quiet = q.agg(["median", "min", "max"]).round(3).unstack("ngưỡng")
    z = r[r["sự cố"] != "không"]
    keys = ["nguồn", "sự cố", "cách"]
    by = z.groupby([*keys, "seed"], sort=False).v.agg(lambda x: np.isfinite(x).mean()).groupby(level=[0, 1, 2], sort=False)
    z = z.groupby(keys, sort=False).v
    late = pd.DataFrame({"phát hiện": z.apply(lambda x: np.isfinite(x).mean()), "thấp nhất": by.min(), "cao nhất": by.max(),
                         "trung vị": z.median(), "p95": z.apply(lambda x: np.sort(x)[int(0.95 * len(x))])}).round(3)
    pd.set_option("display.width", 220)
    print("Tỉ lệ lần phát lại 1.000 ảnh không sự cố có báo, theo seed\n", quiet.to_string())
    print("\nSố ảnh từ lúc sự cố đến lúc báo, ngưỡng hiệu chỉnh; thấp nhất, cao nhất là tỉ lệ phát hiện theo seed\n", late.to_string())
    quiet.to_csv(f"{OUT}/compare_false_alarm.csv")
    late.to_csv(f"{OUT}/compare_delay.csv")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["prepare", "run"])
    {"prepare": prepare, "run": run}[p.parse_args().step]()
