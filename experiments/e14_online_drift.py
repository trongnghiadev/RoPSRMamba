"""E14 (bản cục bộ): báo nhầm và độ trễ của bộ phát hiện drift theo cửa sổ (đề tài §6.15.1, §7.1). Mô phỏng trên số đo QC, chưa qua S3/Lambda.

- Luồng ảnh: lấy lượt khám của val và test có hoàn lại, giữ các ảnh cùng lượt đi liền nhau, tới đủ số ảnh. Tham chiếu là ảnh train:
  của chính nguồn đó ("riêng") hoặc của mọi nguồn ("chung", như đề tài viết).
- Ngưỡng: 0,2 cho mọi nguồn, hoặc hiệu chỉnh trên train: chia bệnh nhân làm hai nửa 200 lần, nửa làm tham chiếu, nửa làm luồng; chọn mức mà 95 %
  lần phát lại không báo, không thấp hơn 0,2. Val/test không dùng để chọn ngưỡng.
- Lặp cả hiệu chỉnh lẫn đo báo nhầm với 10 seed. Độ trễ dùng ngưỡng của seed đầu.
- Sự cố xảy ra sau 600 ảnh cộng một đoạn ngẫu nhiên đều trong một cửa sổ, ở luồng RetCam 3 Ostrava: đổi sang Phoenix ICON (cùng bệnh viện), sang Forus Neo
  (HVDROPDB, khác bệnh viện, lấy có hoàn lại từ 160 ảnh), hoặc ảnh bị làm tối, mờ nhân tạo.
    python3 -m experiments.e14_online_drift prepare       (cần lakehouse cục bộ và data/raw)
    python3 -m experiments.e14_online_drift run
    python3 -m experiments.e14_online_drift export        (mốc và ngưỡng cho services/inference/drift.py; cần e14_by_date prepare)
"""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
import pandas as pd

from spark.drift.online import FEATURES, NUMERIC, RESOLUTION, bin_of, build_reference, psi_counts, resolution
from spark.qc.measure import FOV_THRESHOLD, QC_VERSION
from spark.qc.paths import local_path

OUT = "work/e14"
FLOOR = 0.2        # nguồn chỉ có một cỡ ảnh thì PSI không sự cố là hằng số gần 0: ngưỡng hiệu chỉnh sẽ báo mọi cửa sổ
RAW = os.environ.get("RAW_DIR", "data/raw")


def damaged(args):
    """Đo lại QC sau khi làm hỏng ảnh, mỗi kiểu hai mức."""
    i, source, path = args
    g = cv2.imread(local_path(RAW, source, path), cv2.IMREAD_GRAYSCALE)
    out = []
    for kind, x in (("dark50", (g * 0.5).astype(np.uint8)), ("dark20", (g * 0.8).astype(np.uint8)),
                    ("blur2", cv2.GaussianBlur(g, (0, 0), 2)), ("blur05", cv2.GaussianBlur(g, (0, 0), 0.5))):
        out.append({"image_id": i, "kind": kind, "brightness": float(x.mean()), "blur_lapvar": float(cv2.Laplacian(x, cv2.CV_64F).var()),
                    "fov_ratio": float((x > FOV_THRESHOLD).mean())})
    return out


def prepare():
    from pyspark.sql import SparkSession, functions as F
    s = SparkSession.builder.appName("e14").getOrCreate()
    s.sparkContext.setLogLevel("ERROR")
    q = s.table("local.silver.image_qc").select(F.col("_id").alias("image_id"), "brightness", "contrast", "blur_lapvar", "fov_ratio", "width", "height")
    b = s.table("local.bronze.images").where("status = 'ingested'").select(F.col("_id").alias("image_id"), "source", "device", "case_id", "patient_key", "source_path")
    m = s.table("local.gold.manifest").select("image_id", "split")
    d = q.join(b, "image_id").join(m, "image_id", "left").toPandas().sort_values("image_id").reset_index(drop=True)
    s.stop()
    os.makedirs(OUT, exist_ok=True)
    d.drop(columns="source_path").to_parquet(f"{OUT}/qc.parquet", index=False)
    x = d[(d.source == "ostrava") & (d.device == "Clarity RetCam 3")]
    with ProcessPoolExecutor(8) as ex:
        rows = [r for rs in ex.map(damaged, x[["image_id", "source", "source_path"]].itertuples(index=False, name=None), chunksize=50) for r in rs]
    pd.DataFrame(rows).to_parquet(f"{OUT}/damaged.parquet", index=False)
    print(len(d), "ảnh;", len(rows), "ảnh làm hỏng")


def replay(rng, d, n):
    """Chỉ số dòng của một lần phát lại n ảnh: lượt khám lấy có hoàn lại."""
    visits = d["visits"]
    out, k = [], 0
    while k < n:
        v = visits[rng.integers(len(visits))]
        out.append(v)
        k += len(v)
    return np.concatenate(out)[:n]


def group(d):
    d = d.reset_index(drop=True)
    return {"df": d, "visits": [np.asarray(v) for v in d.groupby("case_id").indices.values()]}


def binned(ref, d):
    """Ô histogram của mọi ảnh, để đếm cửa sổ bằng numpy."""
    seen = {v: bin_of(ref, RESOLUTION, v) for v in d[RESOLUTION].unique()}
    return {**{f: np.searchsorted(ref[f]["edges"], d[f].values, side="right") for f in NUMERIC}, RESOLUTION: d[RESOLUTION].map(seen).values}


def windows(ref, b, idx, w):
    """→ {đặc trưng: PSI của từng cửa sổ}."""
    m = len(idx) // w
    out = {}
    for f in FEATURES:
        k = len(ref[f]["counts"])
        x = b[f][idx[:m * w]] + k * np.repeat(np.arange(m), w)
        out[f] = psi_counts(ref[f]["counts"], np.bincount(x, minlength=k * m).reshape(m, k))
    return out


def alerts(p, thr):
    """Cửa sổ nào báo: cùng một đặc trưng vượt ngưỡng ở cửa sổ này và cửa sổ trước."""
    hit = np.zeros(len(next(iter(p.values()))), bool)
    for f, t in thr.items():
        over = p[f] > t
        hit[1:] |= over[1:] & over[:-1]
    return hit


def calibrate(rng, train, w, n, reps, fixed_ref=None, splits=200, features=FEATURES):
    """Ngưỡng riêng từng đặc trưng: phân vị sao cho cả bộ đặc trưng báo ở khoảng 5 % lần phát lại không sự cố."""
    pats, peaks = train.patient_key.unique(), {f: [] for f in features}
    for _ in range(splits):
        half = set(rng.permutation(pats)[:len(pats) // 2])
        side = train.patient_key.isin(half)
        ref, g = fixed_ref or build_reference(train[side]), group(train[~side])
        b = binned(ref, g["df"])
        for _ in range(reps // splits):
            p = windows(ref, b, replay(rng, g, n), w)
            for f in features:
                peaks[f].append(np.minimum(p[f][1:], p[f][:-1]).max())
    peaks = {f: np.array(v) for f, v in peaks.items()}
    for q in np.arange(0.95, 1, 0.0025):
        thr = {f: float(np.quantile(v, q)) for f, v in peaks.items()}
        if np.mean(np.any([peaks[f] > thr[f] for f in features], axis=0)) <= 0.05:
            break
    return {f: max(v, FLOOR) for f, v in thr.items()}


NAMES = {"Ostrava RetCam 3": ("ostrava", "Clarity RetCam 3"), "Ostrava Phoenix ICON": ("ostrava", "Phoenix ICON"),
         "Ostrava cả ba máy": ("ostrava", None), "ROP-VL": ("rop_vl", None)}


# ROP-VL đổi cách cắt ảnh trong năm 2014: trước đó ảnh rộng khoảng 620 px, từ 2015 hầu hết trên 1.000 px và cỡ còn dao động vài phần trăm quanh
# vài mức. Vì vậy mốc là 300 ảnh train gần nhất, không lấy trước 2015, và không theo dõi cỡ ảnh. Giữ 300 ảnh vì mốc càng lớn thì ngưỡng hiệu chỉnh
# càng chặt, mà mốc từ 2015 với ngưỡng chặt như thế thì chưa thử được trên ảnh đến sau (experiments/e14_by_date.py).
ROP_VL_SINCE, ROP_VL_LAST = "2015-01-01", 300
BY_DATE = ["exam_date", "case_id", "source_path"]


def with_dates(d):
    """Thêm `exam_date`, `source_path` của ROP-VL; bỏ nguồn khác."""
    path = f"{OUT}/rop_vl_dates.parquet"
    if not os.path.exists(path):
        raise SystemExit(f"thiếu {path}: chạy python3 -m experiments.e14_by_date prepare trước")
    return d.merge(pd.read_parquet(path), on="image_id", validate="one_to_one")


def recent(d, since=ROP_VL_SINCE, last=ROP_VL_LAST):
    """`last` ảnh cuối theo ngày khám kể từ `since`."""
    return d[d.exam_date >= since].sort_values(BY_DATE).tail(last)


def pick(x, source, device):
    return x[(x.source == source) & ((x.device == device) if device else True)]


def load():
    d = pd.read_parquet(f"{OUT}/qc.parquet")
    d[RESOLUTION] = [resolution(a, b) for a, b in zip(d.width, d.height)]
    return d, d[d.split == "train"], d[d.split.isin(["val", "test"])]


def quiet_cell(args):
    """Một nguồn, một cỡ cửa sổ: báo nhầm của bốn cách, và ngưỡng (tham chiếu riêng) của seed đầu."""
    name, w, n, seeds, reps = args
    _, train, live = load()
    mine, g = pick(train, *NAMES[name]), group(pick(live, *NAMES[name]))
    refs = {"riêng": build_reference(mine), "chung": build_reference(train)}
    b = {k: binned(r, g["df"]) for k, r in refs.items()}
    fixed, cal0, got, why = dict.fromkeys(FEATURES, 0.2), None, {}, {f: [] for f in FEATURES}
    for seed in range(seeds):
        rng = np.random.default_rng(seed)
        cal = {"riêng": calibrate(rng, mine, w, n, 1000), "chung": calibrate(rng, mine, w, n, 1000, refs["chung"])}
        cal0 = cal0 or cal["riêng"]
        idx = [replay(rng, g, n) for _ in range(reps)]
        for k, ref in refs.items():
            ps = [windows(ref, b[k], i, w) for i in idx]
            got.setdefault((k, "0,2"), []).append(np.mean([alerts(p, fixed).any() for p in ps]))
            got.setdefault((k, "hiệu chỉnh"), []).append(np.mean([alerts(p, cal[k]).any() for p in ps]))
            if k == "riêng":
                for f in FEATURES:
                    why[f].append(np.mean([alerts(p, {f: 0.2}).any() for p in ps]))
    r = {"nguồn": name, "cửa sổ": w, "bệnh nhân": g["df"].patient_key.nunique()}
    for (k, how), v in got.items():
        r[f"{k}, {how}"] = f"{np.median(v):.3f} ({min(v):.3f}–{max(v):.3f})"
    r.update({f"0,2 chỉ {f}": round(float(np.mean(v)), 3) for f, v in why.items()})
    r.update({f"ngưỡng {f}": round(v, 2) for f, v in cal0.items()})
    return r, cal0


def run(reps=1000, n=1000):
    d, train, live = load()
    bad = pd.read_parquet(f"{OUT}/damaged.parquet")
    cells = [(name, w, n, 10, 500) for name in NAMES for w in (100, 200)]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(quiet_cell, cells))
    quiet = pd.DataFrame([r for r, _ in res])
    own = build_reference(pick(train, *NAMES["Ostrava RetCam 3"]))
    keep = {(c[0], c[1]): (own, cal) for c, (_, cal) in zip(cells, res)}
    # sự cố
    base = group(pick(live, "ostrava", "Clarity RetCam 3"))
    swap = {"đổi sang Phoenix ICON": group(pick(live, "ostrava", "Phoenix ICON"))}
    neo = d[(d.source == "hvdropdb") & (d.device == "Forus 3nethra Neo")]
    swap["đổi sang Forus Neo"] = group(neo)
    for kind, label in (("dark50", "tối 50 %"), ("dark20", "tối 20 %"), ("blur2", "mờ sigma 2"), ("blur05", "mờ sigma 0,5")):
        x = bad[bad.kind == kind].set_index("image_id")
        y = base["df"].copy()
        for f in ("brightness", "blur_lapvar"):
            y[f] = x[f].reindex(y.image_id).values
        swap[label] = group(y)
    rows = []
    for w in (100, 200):
        ref, cal = keep["Ostrava RetCam 3", w]
        b0 = binned(ref, base["df"])
        for label, g in swap.items():
            b1 = binned(ref, g["df"])
            for only, feats in (("đủ ba đặc trưng", FEATURES), ("bỏ độ phân giải", NUMERIC)):
                rng, delay, early = np.random.default_rng(41), [], 0
                for _ in range(reps):
                    at = 600 + int(rng.integers(w))
                    i, j = replay(rng, base, at), replay(rng, g, 1000)
                    seq = {f: np.concatenate([b0[f][i], b1[f][j]]) for f in FEATURES}
                    hit = np.flatnonzero(alerts(windows(ref, seq, np.arange(at + 1000), w), {f: cal[f] for f in feats}))
                    end = (hit + 1) * w - at
                    early += (end <= 0).any()
                    end = end[end > 0]
                    delay.append(end[0] if len(end) else np.inf)
                delay = np.array(delay)
                rows.append({"cửa sổ": w, "sự cố": label, "đặc trưng": only, "phát hiện trong 1.000 ảnh": np.mean(np.isfinite(delay)),
                             "độ trễ trung vị": np.median(delay), "p95": np.sort(delay)[int(0.95 * reps)], "đã báo trước sự cố": early / reps})
    late = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("Tỉ lệ lần phát lại không sự cố (1.000 ảnh) có ít nhất một lần báo: trung vị (nhỏ nhất–lớn nhất) của 10 seed\n", quiet.round(3).to_string(index=False))
    print("\nSố ảnh từ lúc sự cố đến lúc báo (tham chiếu riêng, ngưỡng hiệu chỉnh)\n", late.round(3).to_string(index=False))
    quiet.to_csv(f"{OUT}/false_alarm.csv", index=False)
    late.to_csv(f"{OUT}/delay.csv", index=False)


def export(w=100, n=1000):
    """Tham chiếu riêng và ngưỡng hiệu chỉnh, như cột "riêng, hiệu chỉnh". Tham chiếu phải đúng máy mà đơn vị đang dùng: lấy cả ba máy
    của Ostrava thì luồng chỉ có một máy bị báo suốt. Kịch bản của đề tài là luồng RetCam 3 nên lấy máy đó; đơn vị đổi máy thật thì xuất lại.
    ROP-VL: ảnh gần nhất (`recent`), chỉ độ sáng và độ nét."""
    train = load()[1]
    out = {"qc_version": QC_VERSION, "window": w, "consecutive": 2, "orgs": {}}
    for source, mine, features in (("ostrava", pick(train, *NAMES["Ostrava RetCam 3"]), FEATURES), ("rop_vl", recent(with_dates(train)), NUMERIC)):
        ref, thr = build_reference(mine), calibrate(np.random.default_rng(0), mine, w, n, 1000, features=features)
        out["orgs"][f"org_{source}"] = {"reference": {f: ref[f] for f in features}, "thresholds": thr}
        print(source, len(mine), "ảnh", out["orgs"][f"org_{source}"]["thresholds"])
    with open(f"{OUT}/baseline.json", "w", encoding="utf-8") as f:
        json.dump(out, f)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["prepare", "run", "export"])
    {"prepare": prepare, "run": run, "export": export}[p.parse_args().step]()
