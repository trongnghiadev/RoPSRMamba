"""Chạy quy tắc sửa dữ liệu trên bronze cục bộ, ghi dq.repairs (trước/sau) và silver.images_repaired.

    spark-submit spark/repair/run.py                 # mọi quy tắc trong rules.yaml
    spark-submit spark/repair/run.py --rules none    # 0 quy tắc → 0 thay đổi
    spark-submit spark/repair/run.py --rules R01_label_conflict_exact_dup,R04_png_named_jpg

Số đối tượng bị ảnh hưởng của mỗi quy tắc phải bằng `expect` (data contract); sai thì thoát mã 1.
Bảng trước/sau ghi ra work/stats/repair_report.csv.
"""
import argparse
import os
import sys
import uuid

import yaml
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T

from spark.repair.rules import RULES

HERE = os.path.dirname(os.path.abspath(__file__))
REPAIRS = T.StructType([T.StructField(n, t) for n, t in [
    ("run_id", T.StringType()), ("repair_version", T.StringType()), ("rule_id", T.StringType()), ("action", T.StringType()),
    ("record_id", T.StringType()), ("field", T.StringType()), ("before", T.StringType()), ("after", T.StringType()),
    ("changed_at", T.TimestampType())]])


def load_rules(path=os.path.join(HERE, "rules.yaml")):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def working(spark):
    """Một dòng/tệp với các cột đích ở silver, khởi tạo bằng giá trị như nguồn ghi."""
    b = spark.table("local.bronze.raw_files")
    return (b.withColumn("record_id", F.concat_ws(":", "source", "source_path"))
            .withColumn("status", F.lit("ingested"))
            .withColumn("exclude_reason", F.lit(None).cast("string"))
            .withColumn("flags", F.array().cast("array<string>"))
            .withColumn("format", F.when(F.col("ext").isin("jpg", "jpeg"), F.lit("jpeg")).otherwise(F.col("ext")))
            .withColumn("dup_group", F.lit(None).cast("string"))
            .withColumn("group_key", F.when(F.col("patient_raw").isNotNull(), F.concat_ws(":", "source", "patient_raw")))
            .withColumn("sex", F.coalesce("sex_name", "sex_table"))
            .withColumn("ga", F.col("ga_table")).withColumn("bw", F.col("bw_table"))
            .withColumn("pma", F.col("pma_name"))
            .withColumn("ingest_folder", F.when(F.col("source") == "ostrava", F.lit("images")))
            .withColumn("exif_tags", F.col("exif_n"))
            .withColumn("mask_threshold", F.lit(None).cast("int")))


def included(w):
    return w.where(~F.col("is_mask") & (F.col("status") == "ingested")).select("source", "sha256").distinct().count()


def run(spark, rule_ids=None, write=True):
    cfg = load_rules()
    rules = [r for r in cfg["rules"] if rule_ids is None or r["id"] in rule_ids]
    run_id = "repair-" + uuid.uuid4().hex[:12]
    ctx = {"spark": spark}
    w = working(spark).localCheckpoint()
    changes, report = [], []
    for r in rules:
        before = included(w)
        w2, ch, n = RULES[r["id"]](w, ctx)
        w2 = w2.localCheckpoint()
        ch = (ch.withColumn("run_id", F.lit(run_id)).withColumn("repair_version", F.lit(cfg["repair_version"]))
              .withColumn("rule_id", F.lit(r["id"])).withColumn("action", F.lit(r["action"]))
              .withColumn("changed_at", F.current_timestamp()).select(*REPAIRS.fieldNames()).localCheckpoint())
        changes.append(ch)
        report.append({"rule_id": r["id"], "action": r["action"], "unit": r["expect"]["unit"], "affected": n,
                       "expected": r["expect"]["count"], "ok": n == r["expect"]["count"], "change_rows": ch.count(),
                       "included_before": before, "included_after": included(w2)})
        w = w2
    ch_all = spark.createDataFrame([], REPAIRS)
    for c in changes:
        ch_all = ch_all.unionByName(c)
    if write:
        spark.sql("CREATE NAMESPACE IF NOT EXISTS local.dq")
        spark.sql("CREATE NAMESPACE IF NOT EXISTS local.silver")
        spark.sql("CREATE TABLE IF NOT EXISTS local.dq.repairs (run_id string, repair_version string, rule_id string, "
                  "action string, record_id string, field string, before string, after string, changed_at timestamp) USING iceberg")
        ch_all.writeTo("local.dq.repairs").append()
        (w.withColumn("repair_version", F.lit(cfg["repair_version"])).withColumn("repair_run_id", F.lit(run_id))
         .writeTo("local.silver.images_repaired").createOrReplace())
    return w, ch_all, report, ctx, run_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", help="danh sách id cách nhau bởi dấu phẩy, hoặc 'none'")
    a = ap.parse_args()
    ids = None if not a.rules else ([] if a.rules == "none" else a.rules.split(","))
    spark = SparkSession.builder.appName("repair").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    w, ch, report, ctx, run_id = run(spark, ids)
    import pandas as pd
    rep = pd.DataFrame(report, columns=["rule_id", "action", "unit", "affected", "expected", "ok", "change_rows",
                                        "included_before", "included_after"])
    os.makedirs("work/stats", exist_ok=True)
    rep.to_csv("work/stats/repair_report.csv", index=False)
    print(f"run_id {run_id}; {len(report)} quy tắc; {ch.count()} thay đổi ghi vào dq.repairs")
    print(rep.to_string(index=False))
    extra = {k: v for k, v in ctx.items() if k != "spark"}
    if extra:
        print("chi tiết:", extra)
    bad = rep[~rep.ok.astype(bool)]
    spark.stop()
    if len(bad):
        print("SAI LỆCH với data contract:", ", ".join(bad.rule_id))
        sys.exit(1)


if __name__ == "__main__":
    main()
