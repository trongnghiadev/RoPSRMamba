"""J9: so phân bố QC và embedding của một tập ảnh với tập train của `data_version` (đề tài §6.5, bảng job), ghi
`<catalog>.ml.drift`.

- Tham chiếu: ảnh `split = train` trong `gold.manifest` của tag `--data-version` (mặc định tag `dv-` mới nhất).
- Tập so sánh: mặc định val, test, test_external của cùng tag (bản cục bộ chưa có luồng ảnh mới; khi có thì thay bằng
  ảnh nhập sau thời điểm tạo tag). Theo thiết kế val/test gần phân bố train, test_external (một nguồn khác) là ca phải
  báo; lần chạy đầu cho thấy val/test cũng lệch (xem dưới).
- Đặc trưng QC (`silver.image_qc`): PSI (10 khoảng theo phân vị của train) và KS hai mẫu cho từng đặc trưng.
  Embedding (`silver.embeddings`, trừ trung bình của các ảnh trong manifest rồi chuẩn hóa; J4 trừ trung bình của mọi ảnh): MMD² kernel RBF, p theo hoán vị, tối đa 500
  ảnh mỗi bên. Báo khi PSI > 0,2, hoặc p của KS/MMD < 0,01.
- Lần chạy đầu (22/12) báo cả val/test: J6 không phân tầng theo thiết bị nên tỉ lệ độ phân giải giữa các split lệch thật;
  KS/MMD giả định ảnh độc lập nên p quá nhỏ với ảnh cùng bệnh nhân. Ngưỡng cần hiệu chỉnh ở E14.
- QC và embedding đọc snapshot hiện hành (không ghim theo tag).
- Mỗi lần chạy nối thêm các dòng (run_id, tập, đặc trưng, chỉ số, giá trị, p, ngưỡng, báo, số ảnh, data_version).
    spark-submit spark/jobs/j9_drift.py [--data-version dv-…] [--targets val test test_external]
"""
import argparse
import os
import sys
import uuid
from datetime import datetime, timezone

import numpy as np
from pyspark.sql import SparkSession, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.common.embeddings import EMB_BACKBONE, EMB_PV, centered  # noqa: E402
from spark.drift.metrics import QC_FEATURES, compare  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
OUT = os.environ.get("DRIFT_TABLE", f"{CATALOG}.ml.drift")
ROW = T.StructType([T.StructField(n, t) for n, t in [
    ("run_id", T.StringType()), ("data_version", T.StringType()), ("reference", T.StringType()), ("target", T.StringType()),
    ("feature", T.StringType()), ("metric", T.StringType()), ("value", T.DoubleType()), ("p_value", T.DoubleType()),
    ("threshold", T.DoubleType()), ("alert", T.BooleanType()), ("n_reference", T.LongType()), ("n_target", T.LongType()),
    ("computed_at", T.TimestampType())]])


def latest_tag(spark, manifest):
    names = [r.name for r in spark.sql(f"SELECT name FROM {manifest}.refs WHERE type = 'TAG' AND name LIKE 'dv-%'").collect()]
    if not names:
        raise SystemExit("chưa có tag data_version; chạy J8 trước")
    return max(names, key=tag_key)


def tag_key(name):
    """dv-YYYYMMDD-N → (YYYYMMDD, N) để dv-…-10 đứng sau dv-…-9 (so chuỗi thì ngược lại)."""
    _, day, n = name.split("-")
    return day, int(n)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--data-version")
    p.add_argument("--targets", nargs="+", default=["val", "test", "test_external"])
    args = p.parse_args()
    spark = SparkSession.builder.appName("j9-drift").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    manifest = f"{CATALOG}.gold.manifest"
    dv = args.data_version or latest_tag(spark, manifest)
    m = spark.sql(f"SELECT image_id, split FROM {manifest} VERSION AS OF '{dv}'")
    qc = spark.table(f"{CATALOG}.silver.image_qc").select(F.col("_id").alias("image_id"), *QC_FEATURES)
    emb = (spark.table(f"{CATALOG}.silver.embeddings")
           .where((F.col("backbone_version") == EMB_BACKBONE) & (F.col("preprocess_version") == EMB_PV))
           .select("image_id", "vec"))
    df = m.join(qc, "image_id", "left").join(emb, "image_id", "left").toPandas()
    with_vec = df.vec.notna().values
    mat = np.full((len(df), 0), np.nan)
    if with_vec.any():
        c = centered(np.stack(df.vec[with_vec].values))
        mat = np.zeros((len(df), c.shape[1]), np.float32)
        mat[with_vec] = c
    ref = (df.split == "train").values
    run_id, now, rows = uuid.uuid4().hex[:12], datetime.now(timezone.utc), []
    for t in args.targets:
        cur = (df.split == t).values
        if not cur.any():
            print(f"{t}: không có ảnh trong {dv}, bỏ qua")
            continue
        res = compare({f: df[f].values[ref] for f in QC_FEATURES}, {f: df[f].values[cur] for f in QC_FEATURES},
                      mat[ref & with_vec] if with_vec.any() else None, mat[cur & with_vec] if with_vec.any() else None)
        for f, metric, v, pv, thr, alert in res:
            rows.append((run_id, dv, "train", t, f, metric, float(v), None if pv is None else float(pv), float(thr),
                         bool(alert), int(ref.sum()), int(cur.sum()), now))
        alerts = sorted({f for f, _, _, _, _, a in res if a})
        print(f"{t:14s} n={int(cur.sum()):5d}  báo: {', '.join(alerts) if alerts else 'không'}")
    out = spark.createDataFrame(rows, ROW)
    if spark.catalog.tableExists(OUT):
        out.writeTo(OUT).append()
    else:
        out.writeTo(OUT).using("iceberg").create()
    print(f"J9 {run_id} trên {dv}: {len(rows)} dòng → {OUT}")
    spark.stop()


if __name__ == "__main__":
    main()
