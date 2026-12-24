"""E14, độ tin cậy dự đoán: theo dõi thêm độ tin cậy có giúp phát hiện drift sớm hơn không, và có thêm báo nhầm không (đề tài §6.15.1).

Độ tin cậy là max(p, 1 − p) của mô hình được chọn (DenseNet-121), ở đây dùng |logit| vì cùng thứ tự nên cùng khoảng phân vị. Mô hình tự tin quá
mức trên ảnh đã học nên mốc không lấy từ train được. Mốc và ngưỡng độ tin cậy lấy từ ảnh val, luồng là ảnh test. Đối chiếu với mốc là xác suất
out-of-fold của train. Ba số đo QC giữ mốc train và ngưỡng như `e14_online_drift export`; cách phát lại và luật báo cũng như ở đó.

Luật quyết định, đặt trước khi đo: chỉ theo dõi thêm độ tin cậy nếu (1) báo nhầm của cả bộ không quá 5 % ở mọi luồng, (2) có ít nhất một sự cố được
phát hiện nhiều hơn 10 điểm phần trăm, (3) không sự cố nào kém đi quá 5 điểm.

Kết quả: không bật (experiments/README.md).

Sự cố ngoài các loại ở đó: `gray` là mất màu. Độ sáng, độ nét, cỡ ảnh đo trên ảnh xám nên không đổi, chỉ mô hình thấy.
    python -m experiments.e14_confidence predict       (sau e14_online_drift prepare; cần onnxruntime, data/raw, dump seed; ngắt thì chạy tiếp)
    python -m experiments.e14_confidence run           (cần pandas, kết quả predict, work/stats/final_eval, xác suất out-of-fold)
"""
import argparse
import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

from spark.drift.online import build_reference, psi_counts
from spark.qc.paths import local_path

OUT, RAW, LAKE = "work/e14", os.environ.get("RAW_DIR", "data/raw"), "work/lake"
MODEL = "densenet121.ra_in1k"
FARFUM = 600                                                       # đủ cho luồng 1.000 ảnh lấy có hoàn lại; image_id là SHA256 nên lấy đầu danh sách là ngẫu nhiên
KINDS = ("dark50", "dark20", "blur2", "blur05", "gray")
_session = None


def damage(img, kind):
    if kind == "gray":
        return cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    if kind.startswith("dark"):
        return (img * {"dark50": 0.5, "dark20": 0.8}[kind]).astype(np.uint8)
    return cv2.GaussianBlur(img, (0, 0), {"blur2": 2, "blur05": 0.5}[kind])


def start(path):
    global _session
    import onnxruntime as ort
    cv2.setNumThreads(1)
    o = ort.SessionOptions()
    o.intra_op_num_threads = 1
    _session = ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])


def logit(args):
    from services.inference.handler import silver, tensor
    image_id, kind, source, path = args
    with open(local_path(RAW, source, path), "rb") as f:
        data = f.read()
    if kind != "none":
        data = cv2.imencode(".png", damage(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR), kind), [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()
    png = silver(data)["png"]
    return image_id, kind, None if png is None else float(_session.run(["logit"], {"image": tensor(png)})[0][0])


def predict(workers=6):
    import pyarrow.parquet as pq
    with open("seed/rop_ops/images.ndjson", encoding="utf-8") as f:
        where = {i["_id"]: i["source_path"] for i in map(json.loads, f)}
    q = pq.read_table(f"{OUT}/qc.parquet", columns=["image_id", "source", "device", "split"]).to_pylist()
    farfum = sorted((r for r in q if r["source"] == "farfum"), key=lambda r: r["image_id"])[:FARFUM]
    live = [r for r in q if r["source"] in ("ostrava", "rop_vl") and r["split"] in ("val", "test")]
    neo = [r for r in q if r["device"] == "Forus 3nethra Neo" and r["split"] != "train"]
    jobs = [(r["image_id"], "none", r["source"], where[r["image_id"]]) for r in live + neo + farfum]
    jobs += [(r["image_id"], k, r["source"], where[r["image_id"]]) for k in KINDS for r in live
             if r["device"] == "Clarity RetCam 3" and r["split"] == "test"]
    version = os.listdir(f"{LAKE}/models/{MODEL}")
    if len(version) != 1:
        raise SystemExit(f"cần đúng một phiên bản của {MODEL}, đang có {version}")
    out, done = f"{OUT}/logits_{version[0]}.csv", set()
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = {(r[0], r[1]) for r in csv.reader(f) if len(r) == 3 and r[2]}
    jobs = [j for j in jobs if j[:2] not in done]
    with open(out, "a", encoding="utf-8", newline="") as f, \
            ProcessPoolExecutor(workers, initializer=start, initargs=(f"{LAKE}/models/{MODEL}/{version[0]}/model.onnx",)) as ex:
        w = csv.writer(f)
        for n, r in enumerate(ex.map(logit, jobs, chunksize=8), 1):
            w.writerow(["" if x is None else x for x in r])
            f.flush()                                              # ngắt giữa chừng thì tệp vẫn trọn dòng
            if n % 500 == 0:
                print(n, "/", len(jobs), flush=True)
    print(out, len(done), "có sẵn,", len(jobs), "mới")


def reference(v, bins=10):
    edges = np.unique(np.quantile(v, np.linspace(0, 1, bins + 1)[1:-1]))
    return {"edges": edges, "counts": np.bincount(np.searchsorted(edges, v, side="right"), minlength=len(edges) + 1)}


def psi_of(ref, v, idx, w):
    """PSI độ tin cậy của từng cửa sổ, như e14_online_drift.windows cho một đặc trưng."""
    k, m = len(ref["counts"]), len(idx) // w
    x = np.searchsorted(ref["edges"], v[idx[:m * w]], side="right") + k * np.repeat(np.arange(m), w)
    return psi_counts(ref["counts"], np.bincount(x, minlength=k * m).reshape(m, k))


def threshold(rng, d, w=100, n=1000, splits=200, reps=5):
    """Như calibrate: chia bệnh nhân làm hai nửa, 95 % lần phát lại không báo, không dưới FLOOR."""
    from experiments.e14_online_drift import FLOOR, group, replay
    pats, peaks = d.patient_key.unique(), []
    for _ in range(splits):
        side = d.patient_key.isin(set(rng.permutation(pats)[:len(pats) // 2]))
        ref, g = reference(d.conf[side].values), group(d[~side])
        for _ in range(reps):
            p = psi_of(ref, g["df"].conf.values, replay(rng, g, n), w)
            peaks.append(np.minimum(p[1:], p[:-1]).max())
    return max(float(np.quantile(peaks, 0.95)), FLOOR)


def table():
    """qc.parquet + |logit|: `conf` của mô hình phục vụ (ảnh ngoài train), `oof` của ảnh train; `rop` là nhãn của ảnh test."""
    import glob

    import pandas as pd
    from experiments.e14_online_drift import RESOLUTION, resolution
    d = pd.read_parquet(f"{OUT}/qc.parquet")
    d[RESOLUTION] = [resolution(a, b) for a, b in zip(d.width, d.height)]
    files = glob.glob(f"{OUT}/logits_*.csv"), glob.glob(f"{LAKE}/landing/_colab/kind=oof/*/model={MODEL}/*/oof_probs.parquet")
    if [len(f) for f in files] != [1, 1]:
        raise SystemExit(f"cần đúng một tệp logit và một tệp out-of-fold, đang có {files}")
    z = pd.read_csv(files[0][0], names=["image_id", "kind", "z"]).drop_duplicates(["image_id", "kind"], keep="last")
    z["z"] = z.z.abs()
    d = d.merge(z[z.kind == "none"].rename(columns={"z": "conf"})[["image_id", "conf"]], on="image_id", how="left", validate="one_to_one")
    oof = pd.read_parquet(files[1][0], columns=["image_id", "logit"])
    d = d.merge(oof.assign(oof=oof.logit.abs())[["image_id", "oof"]], on="image_id", how="left", validate="one_to_one")
    y = pd.read_csv("work/stats/final_eval/predictions.csv", usecols=["image_id", "rop_binary"])
    return d.merge(y.rename(columns={"rop_binary": "rop"}), on="image_id", how="left", validate="one_to_one"), z


STREAMS = {"RetCam 3": ("ostrava", "Clarity RetCam 3"), "Phoenix ICON": ("ostrava", "Phoenix ICON"),
           "RetCam Envision": ("ostrava", "Natus RetCam Envision"), "ROP-VL": ("rop_vl", None)}
W = 100


def setup(name):
    """→ (ảnh của luồng, mốc QC, ngưỡng QC, {tên sự cố: bảng ảnh})."""
    from experiments.e14_online_drift import FEATURES, NUMERIC, ROP_VL_SINCE, calibrate, pick, recent, with_dates
    every, z = table()
    x, features = pick(every, *STREAMS[name]), FEATURES
    train = x[x.split == "train"]
    if name == "ROP-VL":
        x, features = with_dates(x), NUMERIC
        x = x[x.exam_date >= ROP_VL_SINCE]
        train = recent(x[x.split == "train"])
    ref = build_reference(train)
    return x, ref, calibrate(np.random.default_rng(0), train, W, 1000, 1000, features=features), incidents(name, every, z, x[x.split == "test"])


def quiet(args):
    """Báo nhầm của một luồng test, một seed: chỉ QC, chỉ độ tin cậy (mốc val hoặc out-of-fold), cả hai."""
    name, (x, ref, thr, _), seed, reps = args
    from experiments.e14_online_drift import alerts, binned, group, replay, windows
    val, test, train = x[x.split == "val"], group(x[x.split == "test"]), x[x.split == "train"]
    old, rng = train.assign(conf=train.oof), np.random.default_rng(seed)
    b, live = binned(ref, test["df"]), test["df"].conf.values
    refs = {"val": reference(val.conf.values), "oof": reference(old.conf.values)}
    t = {"val": threshold(rng, val), "oof": threshold(rng, old)}
    hit = []
    for _ in range(reps):
        i = replay(rng, test, 1000)
        c = [alerts({"c": psi_of(refs[k], live, i, W)}, {"c": t[k]}).any() for k in t]
        hit.append([alerts(windows(ref, b, i, W), thr).any(), *c])
    qc, by_val, by_oof = np.array(hit).T
    return {"luồng": name, "ảnh val": len(val), "bệnh nhân val": val.patient_key.nunique(), "ảnh test": len(live), "seed": seed, "ngưỡng, mốc val": t["val"],
            "ngưỡng, mốc oof": t["oof"], "QC": qc.mean(), "tin cậy, mốc val": by_val.mean(), "tin cậy, mốc oof": by_oof.mean(), "QC + tin cậy": (qc | by_val).mean()}


def incidents(name, every, z, base):
    """→ {tên sự cố: bảng ảnh}. `base` là ảnh test của luồng; ảnh thay thế đều là ảnh mô hình chưa học."""
    import pandas as pd
    from experiments.e14_online_drift import pick
    new = every[(every.split != "train") & every.conf.notna()]
    test = new[new.split == "test"]
    out = {"đổi sang Forus Neo": pick(new, "hvdropdb", "Forus 3nethra Neo"), "đổi sang RetCam 3 (FARFUM)": pick(new, "farfum", "Clarity RetCam 3")}
    out |= {f"đổi sang {k}": pick(test, *v) for k, v in STREAMS.items() if v[0] == "ostrava" and k != name}
    if name == "RetCam 3":
        bad = pd.read_parquet(f"{OUT}/damaged.parquet")
        for kind, label in zip(KINDS, ("tối 50 %", "tối 20 %", "mờ sigma 2", "mờ sigma 0,5", "mất màu")):
            y = base.assign(conf=z[z.kind == kind].set_index("image_id").z.reindex(base.image_id).values)
            if kind != "gray":
                q = bad[bad.kind == kind].set_index("image_id")
                y = y.assign(**{f: q[f].reindex(base.image_id).values for f in ("brightness", "blur_lapvar")})
            out[label] = y[y.conf.notna()]
    sick = base.case_id.isin(base.case_id[base.rop == 1])
    out |= {"chỉ còn lượt khám có ROP (không phải lỗi ảnh)": base[sick], "chỉ còn lượt khám không ROP (không phải lỗi ảnh)": base[~sick]}
    return out


def late(args):
    name, kind, (x, ref, thr, bad), reps = args
    from experiments.e14_online_drift import FEATURES, alerts, binned, group, replay, windows
    val, base, g = x[x.split == "val"], group(x[x.split == "test"]), group(bad[kind])
    c, t, rng = reference(val.conf.values), threshold(np.random.default_rng(0), val), np.random.default_rng(41)
    b0, b1, delay = binned(ref, base["df"]), binned(ref, g["df"]), {"QC": [], "tin cậy": [], "tin cậy, ngưỡng tốt nhất": [], "QC + tin cậy": []}
    # cận trên, không dùng được thật: ngưỡng chỉnh ngay trên luồng test cho báo nhầm 5 %
    calm = [psi_of(c, base["df"].conf.values, replay(rng, base, 1000), W) for _ in range(1000)]
    best = float(np.quantile([np.minimum(p[1:], p[:-1]).max() for p in calm], 0.95))
    for _ in range(reps):
        at = 200 + int(rng.integers(W))
        i, j = replay(rng, base, at), replay(rng, g, 1000)
        qc = alerts(windows(ref, {f: np.concatenate([b0[f][i], b1[f][j]]) for f in FEATURES}, np.arange(at + 1000), W), thr)
        v = np.concatenate([base["df"].conf.values[i], g["df"].conf.values[j]])
        p = {"c": psi_of(c, v, np.arange(len(v)), W)}
        cf = alerts(p, {"c": t})
        for k, hit in (("QC", qc), ("tin cậy", cf), ("tin cậy, ngưỡng tốt nhất", alerts(p, {"c": best})), ("QC + tin cậy", qc | cf)):
            end = (np.flatnonzero(hit) + 1) * W - at
            delay[k].append(end[end > 0][0] if (end > 0).any() else np.inf)
    row = {"luồng": name, "sự cố": kind, "ảnh sự cố": len(g["df"]), "ngưỡng": t, "ngưỡng tốt nhất": best}
    for k, v in delay.items():
        row |= {f"{k}: phát hiện": float(np.isfinite(v).mean()), f"{k}: trung vị": float(np.median(v))}
    return row


def harm(every):
    """Ảnh hỏng làm hại kết luận của mô hình tới đâu: AUC, tỉ lệ đổi kết luận, độ nhạy và độ đặc hiệu ở ngưỡng phục vụ (xác suất 0,5).
    Khoảng 95 % của mức đổi AUC so với ảnh gốc lấy mẫu lại theo bệnh nhân."""
    import glob

    import pandas as pd
    z = pd.read_csv(glob.glob(f"{OUT}/logits_*.csv")[0], names=["image_id", "kind", "z"]).drop_duplicates(["image_id", "kind"], keep="last")
    d = every[(every.source == "ostrava") & (every.device == "Clarity RetCam 3") & (every.split == "test")][["image_id", "rop", "patient_key"]]
    p = z.pivot(index="image_id", columns="kind", values="z").loc[d.image_id]
    sick, out, rng = d.rop.values == 1, [], np.random.default_rng(0)
    who = [np.asarray(i) for i in d.reset_index(drop=True).groupby("patient_key").indices.values()]
    draws = [np.concatenate([who[k] for k in rng.integers(len(who), size=len(who))]) for _ in range(2000)]
    draws = [i for i in draws if sick[i].any() and not sick[i].all()]

    def auc(v, y):
        a, b = v[y][:, None], v[~y]
        return (a > b).mean() + (a == b).mean() / 2
    for k in ("none", *KINDS):
        v = p[k].values
        low, high = np.quantile([auc(v[i], sick[i]) - auc(p["none"].values[i], sick[i]) for i in draws], [0.025, 0.975])
        out.append({"ảnh": k, "AUC": auc(v, sick), "đổi AUC, thấp": low, "đổi AUC, cao": high, "đổi kết luận": ((v >= 0) != (p["none"].values >= 0)).mean(), "độ nhạy": (v[sick] >= 0).mean(),
                    "độ đặc hiệu": (v[~sick] < 0).mean(), "|logit| trung vị": np.median(np.abs(v))})
    return pd.DataFrame(out)


def run(reps=1000):
    import pandas as pd
    every, z = table()
    live = every[every.source.isin(["ostrava", "rop_vl"]) & every.split.isin(["val", "test"])]
    hurt = z[z.kind.isin(KINDS) & z.image_id.isin(live.image_id[(live.device == "Clarity RetCam 3") & (live.split == "test")])]
    miss = int(live.conf.isna().sum()) + len(KINDS) * int(((live.device == "Clarity RetCam 3") & (live.split == "test")).sum()) - int(hurt.z.notna().sum())
    if miss:
        raise SystemExit(f"còn {miss} ảnh chưa có dự đoán, chạy predict tiếp")
    with ProcessPoolExecutor(6) as ex:
        ready = dict(zip(STREAMS, ex.map(setup, STREAMS)))
        q = ex.map(quiet, [(n, s, seed, 500) for n, s in ready.items() for seed in range(10)])
        t = ex.map(late, [(n, k, ready[n], reps) for n in ("RetCam 3", "ROP-VL") for k in ready[n][3]])
        q, t = pd.DataFrame(q), pd.DataFrame(t)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    s = q.drop(columns="seed").groupby(["luồng", "ảnh val", "bệnh nhân val", "ảnh test"], sort=False).agg(["median", "min", "max"])
    print("Tỉ lệ lần phát lại 1.000 ảnh không sự cố mà vẫn báo, 10 seed\n", s.round(3).T.to_string())
    print("\nPhát hiện trong 1.000 ảnh, số ảnh đến lúc báo\n", t.round(3).to_string(index=False))
    h = harm(every)
    print("\nRetCam 3 của Ostrava, test: kết luận của mô hình trên ảnh hỏng\n", h.round(3).to_string(index=False))
    h.to_csv(f"{OUT}/confidence_harm.csv", index=False)
    q.to_csv(f"{OUT}/confidence_false_alarm.csv", index=False)
    t.to_csv(f"{OUT}/confidence_delay.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["predict", "run"])
    {"predict": predict, "run": run}[p.parse_args().step]()
