"""J2: nhãn thống nhất `local.silver.labels` từ `local.bronze.raw_files` theo spark/labels/label_map.yaml.

Bảng ánh xạ nhỏ (vài chục cặp nhãn gốc) dựng trên driver rồi broadcast join, không dùng UDF. Nhãn gốc không có
trong bảng và không nằm trong allow_unmapped làm job dừng (data contract), không ghi bảng.
    spark-submit spark/jobs/j2_labels.py
"""
import os
import sys

from pyspark.sql import SparkSession, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.labels.mapping import allowed_unmapped, load, unify  # noqa: E402

SCHEMA = T.StructType([
    T.StructField("source", T.StringType()), T.StructField("label_raw", T.StringType()),
    T.StructField("plus_raw", T.StringType()), T.StructField("rop_binary", T.IntegerType()),
    T.StructField("rop_stage", T.IntegerType()), T.StructField("aggressive_rop", T.BooleanType()),
    T.StructField("plus_status", T.StringType()), T.StructField("treated", T.BooleanType()),
    T.StructField("other_pathology", T.StringType()), T.StructField("mapping_version", T.StringType()),
    T.StructField("unmapped_label", T.BooleanType()),
])


def mapping_table(spark, m, keys):
    rows, bad = [], []
    for src, lab, plus in keys:
        u, ok = unify(m, src, lab, plus)
        if not ok and lab not in allowed_unmapped(m, src):
            bad.append((src, lab))
        rows.append((src, lab, plus, u["rop_binary"], u["rop_stage"], u["aggressive_rop"], u["plus_status"],
                     u["treated"], u["other_pathology"], u["mapping_version"], not ok))
    if bad:
        raise SystemExit(f"nhãn gốc chưa có trong label_map {m['mapping_version']}: {sorted(set(bad))}")
    return spark.createDataFrame(rows, SCHEMA)


def build(spark, raw, m):
    img = raw.where(~F.col("is_mask"))
    keys = [tuple(r) for r in img.select("source", "label_raw", "plus_raw").distinct().collect()]
    lm = mapping_table(spark, m, keys)
    on = [img.source == lm.source, img.label_raw.eqNullSafe(lm.label_raw), img.plus_raw.eqNullSafe(lm.plus_raw)]
    return (img.join(F.broadcast(lm), on, "left")
            .select(img.source, "source_path", "sha256", img.label_raw, img.plus_raw,
                    *[c for c in lm.columns if c not in ("source", "label_raw", "plus_raw")]))


def main():
    spark = SparkSession.builder.appName("j2-labels").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    out = build(spark, spark.table("local.bronze.raw_files"), load())
    spark.sql("CREATE NAMESPACE IF NOT EXISTS local.silver")
    out.writeTo("local.silver.labels").createOrReplace()
    t = spark.table("local.silver.labels")
    print("silver.labels:", t.count(), "dòng; chưa ánh xạ:", t.where("unmapped_label").groupBy("source", "label_raw").count().collect())
    t.groupBy("source", "rop_binary").count().orderBy("source", "rop_binary").show(30, truncate=False)
    spark.stop()


if __name__ == "__main__":
    main()
