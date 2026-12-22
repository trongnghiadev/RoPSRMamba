"""E2 (tầng embedding): embedding Colab có dùng được để khử trùng không, so với tương quan mạch máu của J4.

Embedding: `silver.embeddings` (backbone EMB_BACKBONE, ảnh silver pv-0.1), trừ vector trung bình rồi chuẩn hóa lại
(như spark/jobs/j4_dedup.py); cột "thô" là cosine chưa trừ.
1. Mẫu gán tay 200 cặp (`ref/e2_labels.csv`, cặp ứng viên của J4): AUC của từng điểm, và precision/recall ở ngưỡng
   cho F1 cao nhất (ngưỡng chọn ngay trên mẫu, nên là cận trên lạc quan).
2. Khối Shenzhen × ROP-VL (mọi cặp ảnh, đáp án 22 cặp của khảo sát): với mỗi ảnh ROP-VL trong 22 cặp, ảnh Shenzhen
   đúng đứng thứ mấy theo cosine (recall@1/@5/@10), và precision/recall khi dùng ngưỡng cosine trên cả khối (không qua
   pHash): embedding có thay được tầng lọc ứng viên hay không.
    docker compose -f docker/compose.yaml exec spark python3 -m experiments.e2_embedding   -> work/stats/e2/e2_embedding.csv
"""
import hashlib
import os

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession

from spark.common.embeddings import EMB_BACKBONE, EMB_PV, centered
from spark.jobs.j4_dedup import MIN_CORR

RAW = "data/raw"
OUT = "work/stats/e2"


def auc(score, y):
    """AUC (Mann–Whitney): xác suất cặp trùng có điểm cao hơn cặp không trùng."""
    s, y = np.asarray(score, float), np.asarray(y, bool)
    pos, neg = s[y], s[~y]
    return float(((pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()) / (len(pos) * len(neg)))


def best_f1(score, y):
    """(F1, ngưỡng, precision, recall) ở ngưỡng `điểm ≥ t` cho F1 cao nhất; sắp một lần, cộng dồn."""
    s, y = np.asarray(score, float), np.asarray(y, bool)
    o = np.argsort(-s, kind="stable")
    s, y = s[o], y[o]
    last = np.r_[s[1:] != s[:-1], True]               # vị trí cuối mỗi nhóm điểm bằng nhau
    tp, k = np.cumsum(y)[last], (np.arange(1, len(s) + 1))[last]
    prec, rec = tp / k, tp / y.sum()
    f1 = np.where(tp > 0, 2 * prec * rec / np.maximum(prec + rec, 1e-12), 0)
    i = int(np.argmax(f1))
    return float(f1[i]), float(s[last][i]), float(prec[i]), float(rec[i])


def main():
    spark = SparkSession.builder.appName("e2-embedding").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    e = spark.table("local.silver.embeddings").where(f"backbone_version = '{EMB_BACKBONE}' AND preprocess_version = '{EMB_PV}'").select("image_id", "vec").toPandas()
    idx = {k: i for i, k in enumerate(e.image_id)}
    raw = np.stack(e.vec.values).astype(np.float32)
    raw /= np.linalg.norm(raw, axis=1, keepdims=True)
    cen = centered(raw)
    rows = []

    # 1. mẫu gán tay
    lab = pd.read_csv("ref/e2_labels.csv").merge(
        spark.table("local.silver.dup_pairs").select("a", "b", "vessel_corr").toPandas(), on=["a", "b"])
    assert len(lab) == 200
    y = (lab.label == "dup").values
    lab["emb_raw"] = [float(raw[idx[a]] @ raw[idx[b]]) for a, b in zip(lab.a, lab.b)]
    lab["emb_cos"] = [float(cen[idx[a]] @ cen[idx[b]]) for a, b in zip(lab.a, lab.b)]
    for col in ("vessel_corr", "emb_cos", "emb_raw"):
        f1, t, p, r = best_f1(lab[col], y)
        rows.append({"part": "hand_200", "score": col, "auc": round(auc(lab[col], y), 3), "best_f1": round(f1, 3),
                     "threshold": round(float(t), 3), "precision": round(p, 3), "recall": round(r, 3),
                     "dup_min": round(lab[col][y].min(), 3), "not_dup_median": round(lab[col][~y].median(), 3)})
    p = lab.vessel_corr >= MIN_CORR
    rows.append({"part": "hand_200", "score": f"vessel_corr≥{MIN_CORR} (J4)", "threshold": MIN_CORR,
                 "precision": round((p & y).sum() / p.sum(), 3), "recall": round((p & y).sum() / y.sum(), 3)})

    # 2. khối Shenzhen × ROP-VL
    b = spark.table("local.bronze.images").select("_id", "source").toPandas()
    rv = [i for i in b[b.source == "rop_vl"]._id if i in idx]
    sz = [i for i in b[b.source == "shenzhen"]._id if i in idx]
    ov = pd.read_csv(f"{RAW}/rop_vl/_inspect/overlap_shenzhen.csv")
    sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()          # noqa: E731 — _id = SHA256 tệp
    truth = [(sha(f"{RAW}/rop_vl/extracted/Image/{a}"), sha(f"{RAW}/shenzhen/extracted/ROP dataset/image/{s}"))
             for a, s in zip(ov.ropvl, ov.shz)]
    assert len(truth) == 22 and all(a in idx and s in idx for a, s in truth)
    A, B = cen[[idx[i] for i in rv]], cen[[idx[i] for i in sz]]
    S = A @ B.T
    ia, ib = {k: i for i, k in enumerate(rv)}, {k: i for i, k in enumerate(sz)}
    T = np.zeros_like(S, bool)
    for a, s in truth:
        T[ia[a], ib[s]] = True
    ranks = [int((S[ia[a]] > S[ia[a], ib[s]]).sum()) + 1 for a, s in truth]
    f1, t, prec, rec = best_f1(S.ravel(), T.ravel())
    rows.append({"part": f"cross_{len(rv)}x{len(sz)}", "score": "emb_cos", "auc": round(auc_fast(S, T), 4),
                 "best_f1": round(f1, 3), "threshold": round(float(t), 3), "precision": round(prec, 3), "recall": round(rec, 3),
                 "recall_at_1": np.mean([r <= 1 for r in ranks]).round(3), "recall_at_5": np.mean([r <= 5 for r in ranks]).round(3),
                 "recall_at_10": np.mean([r <= 10 for r in ranks]).round(3), "rank_max": max(ranks),
                 "dup_min": round(float(S[T].min()), 3), "not_dup_median": round(float(np.median(S[~T])), 3)})
    os.makedirs(OUT, exist_ok=True)
    out = pd.DataFrame(rows)
    out.to_csv(f"{OUT}/e2_embedding.csv", index=False)
    print(out.to_string(index=False))
    print("hạng của ảnh Shenzhen đúng:", sorted(ranks))
    spark.stop()


def auc_fast(S, T):
    """AUC trên ma trận lớn: hạng của 22 điểm dương trong mọi điểm âm."""
    neg = np.sort(S[~T])
    pos = S[T]
    return float(np.mean([np.searchsorted(neg, v, "left") + 0.5 * (np.searchsorted(neg, v, "right") - np.searchsorted(neg, v, "left"))
                          for v in pos]) / len(neg))


if __name__ == "__main__":
    main()
