"""E11: chỉ số mô hình bị thổi phồng bao nhiêu khi dữ liệu không được sửa (đề tài §7.1, RQ7).

    docker compose -f docker/compose.yaml run --rm --no-deps spark python3 -m experiments.e11_repair export   # Iceberg → work/e11/files.csv
    python -m experiments.e11_repair                                                                          # → work/e11/results.json

Mọi phiên bản dùng cùng embedding ResNet-34 (ImageNet, không tinh chỉnh) và cùng bộ phân loại; chỉ khác bộ ảnh và cách chia:
- `a`  gộp thô: mọi tệp có nhãn, giữ bản trùng và ảnh mâu thuẫn nhãn, chia ngẫu nhiên theo tệp.
- `b`  khử trùng (một ảnh mỗi nhóm trùng), chia theo mã bệnh nhân nguồn ghi; chưa cách ly ảnh mâu thuẫn, chưa gộp cặp nghi sinh đôi.
- `c`  sửa đủ: ảnh trong manifest của J6, chia theo nhóm của J6 (bệnh nhân, sinh đôi, ảnh trùng).
- `c_anh`  ảnh của `c` nhưng chia ngẫu nhiên theo ảnh: hiệu với `c` chỉ do rò rỉ.
- `d`  như `c`, bỏ ảnh nghi sai nhãn khỏi phần huấn luyện, chấm trên đủ ảnh của `c`.

Chấm chéo 5 phần, lặp 5 lần. AUC chỉ tính trên cặp ảnh cùng phần (mỗi phần một mô hình, thang điểm khác nhau). CI 95 % bootstrap theo nhóm bệnh nhân,
cùng mẫu bốc cho mọi phiên bản. Shenzhen không nằm trong phiên bản nào: huấn luyện trên cả phiên bản rồi chấm Shenzhen là thước đo chung.
"""
import csv
import glob
import json
import os
import sys
import time

import numpy as np

from experiments.ensemble import fit_logistic, folds

OUT, FLAGS = "work/e11", "work/stats/label_issues/flags.csv"
EXTERNAL, K, REPEATS, BOOT, SEED = "shenzhen", 5, 5, 1000, 11
L2, NEIGHBOURS = 100.0, 5
L2_GRID = (1.0, 10.0, 1000.0, 10000.0)
ARMS = ("a", "b", "c", "c_anh", "d")


def export():
    """Một dòng mỗi tệp gốc (không tính mask). Ostrava: bảng sửa ghi tệp có chữ in đè, embedding tính trên bản không chữ, nối bằng tên tệp."""
    from pyspark.sql import functions as F

    from spark.common import mongo
    spark = mongo.SparkSession.builder.appName("e11-export").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    last = lambda c: F.element_at(F.split(c, "/"), -1)                       # noqa: E731
    img = spark.table("local.bronze.images")
    by_name = img.where("source = 'ostrava'").select("source", last(F.col("source_path")).alias("name"), F.col("_id").alias("id_name"))
    groups = (spark.table("local.gold.manifest").select("image_id", "split", "split_group")
              .unionByName(spark.table("local.gold.split_excluded").select("image_id", F.lit("").alias("split"), "split_group")))
    rows = (spark.table("local.silver.images_repaired").where("NOT is_mask")
            .select("source", "source_path", "sha256", "patient_raw", "status", last(F.col("source_path")).alias("name"))
            .join(spark.table("local.silver.labels").select("source", "source_path", "rop_binary"), ["source", "source_path"], "left")
            .join(img.select(F.col("_id").alias("sha256"), F.col("_id").alias("id_sha")), "sha256", "left")
            .join(by_name, ["source", "name"], "left").withColumn("image_id", F.coalesce("id_sha", "id_name"))
            .join(groups, "image_id", "left")
            .join(spark.table("local.silver.image_dedup").select(F.col("_id").alias("image_id"), "dup_group"), "image_id", "left")
            .select("source", "source_path", "image_id", "patient_raw", "rop_binary", "status", "dup_group", "split", "split_group")
            .orderBy("source", "source_path").collect())
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/files.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(rows[0].asDict())
        w.writerows([["" if v is None else v for v in r] for r in rows])
    print(len(rows), "tệp; thiếu ảnh hoặc nhóm:", sum(not r["image_id"] or not r["split_group"] for r in rows))


# ---------- các phiên bản dữ liệu ----------

def versions(rows):
    """{phiên bản: danh sách dòng, mỗi dòng có `unit` là đơn vị chia tập}. Không có nguồn test ngoài."""
    rows = sorted((r for r in rows if r["rop_binary"] != ""), key=lambda r: (r["source"], r["source_path"]))
    pool = [r for r in rows if r["source"] != EXTERNAL]
    first, seen = [], set()
    for r in pool:
        keys = {r["image_id"], r["dup_group"] or r["image_id"]}
        if not keys & seen:
            first.append(r)
        seen |= keys
    manifest = {}
    for r in pool:
        if r["split"]:
            manifest.setdefault(r["image_id"], r)

    def unit(rs, f):
        return [{**r, "unit": f(i, r)} for i, r in enumerate(rs)]
    c = list(manifest.values())
    return {"a": unit(pool, lambda i, r: f"tep:{i}"),
            "b": unit(first, lambda i, r: f"{r['source']}:{r['patient_raw']}" if r["patient_raw"] else r["image_id"]),
            "c": unit(c, lambda i, r: r["split_group"]), "c_anh": unit(c, lambda i, r: r["image_id"]), "d": unit(c, lambda i, r: r["split_group"])}


def external(rows):
    """Ảnh Shenzhen trong manifest, bỏ nhóm có dính ảnh nguồn khác để không phiên bản nào thấy trước."""
    linked = {r["split_group"] for r in rows if r["source"] != EXTERNAL}
    out = {r["image_id"]: r for r in rows if r["split"] == "test_external" and r["split_group"] not in linked}
    return list(out.values())


# ---------- mô hình và chỉ số ----------

def logistic(x, y, q, l2=L2):
    m, s = x.mean(0), x.std(0) + 1e-6
    w = fit_logistic((x - m) / s, y, l2, steps=25)
    return w[0] + (q - m) / s @ w[1:]


def neighbours(x, y, q, k=NEIGHBOURS):
    """Bỏ phiếu theo cosine của k ảnh gần nhất: mô hình dễ nhớ ảnh đã thấy nhất."""
    m = x.mean(0)
    x, q = x - m, q - m
    sim = (q / np.linalg.norm(q, axis=1, keepdims=True)) @ (x / np.linalg.norm(x, axis=1, keepdims=True)).T
    top = np.argpartition(-sim, k - 1, axis=1)[:, :k]
    s = np.take_along_axis(sim, top, 1)
    return (s * (2 * y[top] - 1)).sum(1)


MODELS = {"logistic": logistic, "5-NN": neighbours}


def oof(x, y, unit, source, fit, train_ok=None, repeats=REPEATS):
    """(điểm, phần) mỗi ảnh khi ảnh đó không nằm trong phần huấn luyện: hai mảng (repeats, n)."""
    z, part = np.empty((repeats, len(y))), np.empty((repeats, len(y)), dtype=int)
    for r in range(repeats):
        part[r] = folds(unit, source, y, K, np.random.default_rng([SEED, r]))
        for k in range(K):
            t = part[r] == k
            tr = ~t if train_ok is None else ~t & train_ok
            z[r, t] = fit(x[tr], y[tr], x[t])
    return z, part


def pairs_won(y, z, w):
    """(điểm thắng, tổng cặp dương–âm) cho từng dòng trọng số của `w` (b, n); đồng hạng tính nửa."""
    _, inv = np.unique(z, return_inverse=True)
    order, m = np.argsort(inv, kind="stable"), inv.max() + 1
    starts = np.searchsorted(inv[order], np.arange(m))
    pos = np.add.reduceat((w * y)[:, order], starts, axis=1)
    neg = np.add.reduceat((w * (1 - y))[:, order], starts, axis=1)
    return (pos * (np.cumsum(neg, 1) - neg / 2)).sum(1), pos.sum(1) * neg.sum(1)


def auc_in(y, z, part, w, strata=None):
    """AUC chỉ trên cặp cùng phần (và cùng tầng nếu có), trung bình các lần lặp; một giá trị mỗi dòng trọng số."""
    out = []
    for zr, pr in zip(z, part):
        won = total = 0
        key = pr if strata is None else np.unique(np.char.add(pr.astype(str), strata), return_inverse=True)[1]
        for k in np.unique(key):
            i = key == k
            a, b = pairs_won(y[i], zr[i], w[:, i])
            won, total = won + a, total + b
        out.append(won / total)
    return np.mean(out, 0)


def leaks(rows, part):
    """Tỉ lệ ảnh test có cùng ảnh, hay ảnh khác cùng nhóm bệnh nhân, nằm trong phần huấn luyện (trung bình các lần lặp)."""
    out = {}
    for name, key in (("same_image", "image_id"), ("same_group", "split_group")):
        g = np.unique([r[key] for r in rows], return_inverse=True)[1]
        share = []
        for p in part:
            n = np.zeros((g.max() + 1, K), dtype=int)
            np.add.at(n, (g, p), 1)
            share.append(np.mean(n[g].sum(1) > n[g, p]))
        out[name] = float(np.mean(share))
    return out


def summary(v):
    """v[0] là số đo trên mẫu thật, phần còn lại là bootstrap."""
    lo, hi = np.nanpercentile(v[1:], [2.5, 97.5])
    return {"value": float(v[0]), "low": float(lo), "high": float(hi)}


def read_vectors():
    import pyarrow.parquet as pq
    hit = glob.glob("work/lake/landing/_colab/kind=embedding/pv=*/backbone=resnet34*/part-000.parquet")
    if len(hit) != 1:
        raise SystemExit(f"cần đúng một tệp embedding, có {len(hit)}")
    t = pq.ParquetFile(hit[0]).read(columns=["image_id", "vec"])
    return dict(zip(t["image_id"].to_pylist(), t["vec"].combine_chunks().flatten().to_numpy().reshape(len(t), -1).astype(np.float64)))


def run(rows, vec, flagged, models=MODELS, repeats=REPEATS, boot=BOOT):
    data, ext = versions(rows), external(rows)
    groups = sorted({r["split_group"] for r in rows})
    at = {g: i for i, g in enumerate(groups)}
    rng = np.random.default_rng(SEED)
    # dòng 0: mẫu thật; các dòng sau: số lần mỗi nhóm được bốc lại
    draw = np.vstack([np.ones(len(groups)), *(np.bincount(rng.integers(0, len(groups), len(groups)), minlength=len(groups)) for _ in range(boot))])
    ye, xe = np.array([int(r["rop_binary"]) for r in ext]), np.array([vec[r["image_id"]] for r in ext])
    we = draw[:, [at[r["split_group"]] for r in ext]]
    common = {r["image_id"] for r in data["c"]}
    out = {"external_n": len(ext), "arms": {}, "models": {}}
    for m, fit in models.items():
        vals = {}
        for arm in ARMS:
            rs = data[arm]
            y, x = np.array([int(r["rop_binary"]) for r in rs]), np.array([vec[r["image_id"]] for r in rs])
            src, w = np.array([r["source"] for r in rs]), draw[:, [at[r["split_group"]] for r in rs]]
            ok = np.array([r["image_id"] not in flagged for r in rs]) if arm == "d" else None
            z, part = oof(x, y, np.array([r["unit"] for r in rs]), src, fit, ok, repeats)
            keep, seen = np.zeros(len(rs), dtype=bool), set()
            for i, r in enumerate(rs):
                keep[i] = r["image_id"] in common and r["image_id"] not in seen and r["split"] != ""
                seen.add(r["image_id"])
            vals[arm] = {"auc": auc_in(y, z, part, w), "auc_same_source": auc_in(y, z, part, w, src),
                         "auc_common": auc_in(y[keep], z[:, keep], part[:, keep], w[:, keep]),
                         "external": auc_in(ye, fit(x if ok is None else x[ok], y if ok is None else y[ok], xe)[None], np.zeros((1, len(ye)), dtype=int), we),
                         "fold_sd": float(np.std([auc_in(y, z[[i]], part[[i]], np.ones((1, len(y))))[0] for i in range(repeats)]))}
            for s in sorted(set(src)):
                i = src == s
                vals[arm][f"auc_{s}"] = auc_in(y[i], z[:, i], part[:, i], w[:, i])
            out["arms"][arm] = {"files": len(rs), "images": len({r["image_id"] for r in rs}), "positive": float(y.mean()), "units": len({r["unit"] for r in rs}),
                                "trained_without": 0 if ok is None else int((~ok).sum()), "common": int(keep.sum()), **leaks(rs, part)}
            print(m, arm, f"{vals[arm]['auc'][0]:.4f}", flush=True)
        res = {arm: {k: summary(v) if isinstance(v, np.ndarray) else v for k, v in d.items()} for arm, d in vals.items()}
        res["minus"] = {f"{p} - {q}": {k: summary(vals[p][k] - vals[q][k]) for k in ("auc", "auc_same_source", "auc_common", "external")}
                        for p, q in (("a", "c"), ("a", "b"), ("b", "c"), ("c_anh", "c"), ("d", "c"))}
        res["reported_minus_external"] = {arm: summary(vals[arm]["auc"] - vals[arm]["external"]) for arm in ARMS}
        out["models"][m] = res
    return out


def main():
    t0 = time.perf_counter()
    with open(f"{OUT}/files.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(FLAGS, encoding="utf-8") as f:
        flagged = {r["image_id"] for r in csv.DictReader(f)}
    vec = read_vectors()
    out = run(rows, vec, flagged)
    out["l2"] = {str(p): {k: v["value"] for k, v in r["minus"]["a - c"].items()} | {"a": r["a"]["auc"]["value"], "c": r["c"]["auc"]["value"]}
                 for p in L2_GRID for r in [run(rows, vec, flagged, {"logistic": lambda x, y, q, p=p: logistic(x, y, q, p)}, 1, 2)["models"]["logistic"]]}
    out["seconds"] = time.perf_counter() - t0
    with open(f"{OUT}/results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("arms", "external_n", "l2", "seconds")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    export() if sys.argv[1:] == ["export"] else main()
