"""RQ1 — số liệu đầu (đề tài §3 RQ1, E2): pipeline hợp nhất được bao nhiêu nhãn, phát hiện bao nhiêu trùng, mâu thuẫn
và rò rỉ. Chỉ đọc bảng đã có (bronze, silver.labels, silver.dup_pairs, dq.repairs, gold.manifest, gold.split_excluded).

Rò rỉ: so cách chia của J6 (theo nhóm = thành phần liên thông bệnh nhân/trùng) với cách chia ngây thơ theo từng ảnh
(cùng tỉ lệ 70/15/15 trong từng nguồn, chọn ngẫu nhiên, N_SEEDS lần) trên đúng tập ảnh của manifest: đếm nhóm bị
tách ra nhiều split, ảnh thuộc các nhóm đó, và bệnh nhân (`patient_key`) nằm ở nhiều split.
    docker compose -f docker/compose.yaml exec spark python3 -m experiments.rq1_summary   -> work/stats/rq1/rq1.csv
"""
import os

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession

OUT = "work/stats/rq1"
N_SEEDS = 20
FRACTIONS = (0.70, 0.15, 0.15)


def naive_split(df, seed):
    """Chia từng ảnh ngẫu nhiên theo nguồn, cùng tỉ lệ với J6."""
    r = np.random.default_rng(seed)
    out = pd.Series(index=df.index, dtype=object)
    for _, g in df.groupby("source"):
        idx = r.permutation(g.index.values)
        a, b = int(round(len(idx) * FRACTIONS[0])), int(round(len(idx) * (FRACTIONS[0] + FRACTIONS[1])))
        out[idx[:a]], out[idx[a:b]], out[idx[b:]] = "train", "val", "test"
    return out


def leaks(df, split_col):
    """(nhóm ở > 1 split, ảnh trong các nhóm đó, bệnh nhân ở > 1 split)."""
    g = df.groupby("split_group")[split_col].nunique()
    bad = g[g > 1].index
    p = df.dropna(subset=["patient_key"]).groupby("patient_key")[split_col].nunique()
    return len(bad), int(df.split_group.isin(bad).sum()), int((p > 1).sum())


def main():
    spark = SparkSession.builder.appName("rq1").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    q = lambda sql: spark.sql(sql).toPandas()                                   # noqa: E731
    rows = []

    # 1. hợp nhất nhãn: ảnh (sau gộp SHA256) có rop_binary thống nhất (labels.unified, như J6), theo nguồn
    lab = q("""SELECT source, count(*) images, sum(size(also_seen_at)) exact_dup_files,
                      sum(CASE WHEN labels.unified.rop_binary IS NOT NULL THEN 1 ELSE 0 END) with_rop_binary
               FROM local.bronze.images GROUP BY source ORDER BY source""")
    for r in lab.itertuples():
        rows += [{"part": "labels", "source": r.source, "metric": "images", "value": r.images},
                 {"part": "labels", "source": r.source, "metric": "exact_dup_files_merged", "value": r.exact_dup_files},
                 {"part": "labels", "source": r.source, "metric": "with_rop_binary", "value": r.with_rop_binary},
                 {"part": "labels", "source": r.source, "metric": "pct_with_rop_binary",
                  "value": round(100 * r.with_rop_binary / r.images, 1)}]
    tot = lab[["images", "exact_dup_files", "with_rop_binary"]].sum()
    rows += [{"part": "labels", "source": "all", "metric": "images", "value": int(tot.images)},
             {"part": "labels", "source": "all", "metric": "exact_dup_files_merged", "value": int(tot.exact_dup_files)},
             {"part": "labels", "source": "all", "metric": "pct_with_rop_binary",
              "value": round(100 * tot.with_rop_binary / tot.images, 1)}]

    # 2. trùng gần đúng (J4)
    d = q("""SELECT CASE WHEN source_a = source_b THEN 'within_source' ELSE 'cross_source' END kind, count(*) n
             FROM local.silver.dup_pairs WHERE is_dup GROUP BY 1""")
    for r in d.itertuples():
        rows.append({"part": "near_dup", "source": "all", "metric": f"pairs_{r.kind}", "value": r.n})
    rows.append({"part": "near_dup", "source": "all", "metric": "dup_groups",
                 "value": int(q("SELECT count(DISTINCT dup_group) n FROM local.silver.image_dedup").n[0])})
    g = q("""SELECT source, count(*) n FROM local.silver.image_dedup WHERE dup_group IS NOT NULL GROUP BY source""")
    for r in g.itertuples():
        rows.append({"part": "near_dup", "source": r.source, "metric": "images_in_dup_group", "value": r.n})

    # 3. mâu thuẫn / sửa dữ liệu: số theo đơn vị của từng luật (work/stats/repair_report.csv, do spark/repair/run.py
    #    ghi ở lần repair mới nhất) và số tệp bị đổi trong dq.repairs của đúng lần đó
    rr = pd.read_csv("work/stats/repair_report.csv")
    files = q("""SELECT rule_id, count(DISTINCT record_id) n FROM local.dq.repairs
                 WHERE run_id = (SELECT max_by(run_id, changed_at) FROM local.dq.repairs) GROUP BY rule_id""")
    files = dict(zip(files.rule_id, files.n))
    for r in rr.itertuples():
        rows.append({"part": "repairs", "source": "all", "metric": f"{r.rule_id}:{r.action}:{r.unit}", "value": int(r.affected)})
        rows.append({"part": "repairs", "source": "all", "metric": f"{r.rule_id}:files_changed", "value": int(files.get(r.rule_id, 0))})
        if r.action == "quarantine":
            rows.append({"part": "repairs", "source": "all", "metric": f"{r.rule_id}:images_quarantined",
                         "value": int(r.included_before - r.included_after)})

    # 4. rò rỉ: J6 so với chia ngây thơ theo ảnh
    m = q("SELECT image_id, split, source, split_group, patient_key FROM local.gold.manifest WHERE split <> 'test_external'")
    j6 = leaks(m, "split")
    naive = np.array([leaks(m.assign(naive=naive_split(m, s)), "naive") for s in range(N_SEEDS)])
    for name, k in (("groups_split", 0), ("images_in_split_groups", 1), ("patients_split", 2)):
        rows.append({"part": "leakage", "source": "all", "metric": f"j6_{name}", "value": j6[k]})
        rows.append({"part": "leakage", "source": "all", "metric": f"naive_{name}_mean", "value": round(naive[:, k].mean(), 1)})
        rows.append({"part": "leakage", "source": "all", "metric": f"naive_{name}_min", "value": int(naive[:, k].min())})
    pk = m.dropna(subset=["patient_key"]).groupby("patient_key").size()
    rows.append({"part": "leakage", "source": "all", "metric": "patients_multi_image", "value": int((pk > 1).sum())})
    rows.append({"part": "leakage", "source": "all", "metric": "images", "value": len(m)})
    rows.append({"part": "leakage", "source": "all", "metric": "images_no_patient_key", "value": int(m.patient_key.isna().sum())})
    rows.append({"part": "leakage", "source": "all", "metric": "groups_multi_image", "value": int((m.groupby("split_group").size() > 1).sum())})
    ex = q("SELECT exclude_reason, count(*) n FROM local.gold.split_excluded GROUP BY exclude_reason")
    for r in ex.itertuples():
        rows.append({"part": "leakage", "source": "all", "metric": f"excluded_{r.exclude_reason}", "value": r.n})

    os.makedirs(OUT, exist_ok=True)
    out = pd.DataFrame(rows)
    out["value"] = [int(v) if float(v).is_integer() else v for v in out.value]
    out.to_csv(f"{OUT}/rq1.csv", index=False)
    print(out.to_string(index=False))
    spark.stop()


if __name__ == "__main__":
    main()
