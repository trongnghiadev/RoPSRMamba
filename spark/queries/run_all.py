"""Chạy Q1–Q10, ghi kết quả Parquet vào work/stats/qNN_*, in thời gian từng truy vấn.

Chạy trong container spark:  spark-submit spark/queries/run_all.py
"""
import os
import sys
import time

sys.path.insert(0, os.getcwd())

from spark.common import mongo  # noqa: E402
from spark.queries import queries as Q  # noqa: E402

OUT = os.environ.get("STATS_DIR", "work/stats")


def main():
    spark = mongo.session("rop-queries")
    spark.sparkContext.setLogLevel("ERROR")
    jobs = [
        ("q01_counts", Q.q01_counts), ("q02_labels", Q.q02_label_distribution), ("q03_rop_ga_bw", Q.q03_rop_by_ga_bw),
        ("q04_duplicates", Q.q04_duplicates), ("q05_quality", Q.q05_quality), ("q06_followup", Q.q06_patient_followup),
        ("q07_confusion", Q.q07_confusion), ("q08_drift", Q.q08_drift), ("q09_permissions", Q.q09_permissions),
        ("q10_activity", Q.q10_activity),
    ]
    for name, fn in jobs:
        t = time.perf_counter()
        res = fn(spark)
        parts = res if isinstance(res, tuple) else (res,)
        rows = []
        for i, df in enumerate(parts):
            path = os.path.join(OUT, name if len(parts) == 1 else f"{name}_{i + 1}")
            df.write.mode("overwrite").parquet(path)
            rows.append(spark.read.parquet(path).count())
        print(f"{name:18s} {time.perf_counter() - t:6.2f} s  rows={rows}", flush=True)
    spark.stop()


if __name__ == "__main__":
    main()
