"""J7: data contracts (spark/contracts/checks.py) trên `<catalog>.gold.manifest`; ghi `<catalog>.dq.results`, không đạt → thoát mã 1.

Mỗi lần chạy có `run_id`; `dq.results` chỉ ghi thêm (append), kèm snapshot của manifest đã kiểm, `split_version`,
`contract_version`. J8 (tạo shard và tag `data_version`) chỉ chạy khi lần J7 gần nhất trên đúng snapshot đó đạt hết, và
tự chạy C14 (số mẫu trong shard = số dòng manifest mỗi split, `checks.shard_count`) trước khi tạo tag. Các bảng silver đối
chiếu (tiền xử lý, dedup, sửa dữ liệu, QC) đọc bản mới nhất, không ghi snapshot của chúng.
Tệp silver kiểm ở LAKE_DIR (mặc định work/lake), cùng chỗ J5 ghi. MANIFEST_TABLE / DQ_TABLE đổi bảng đầu vào / kết quả
(test dùng để chạy cả job trên bản manifest bị phá cố ý).
    spark-submit spark/jobs/j7_contracts.py
"""
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone

from pyspark.sql import SparkSession, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.contracts import checks as C  # noqa: E402
from spark.split.assign import FRACTIONS  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
LAKE = os.environ.get("LAKE_DIR", "work/lake")
MANIFEST = os.environ.get("MANIFEST_TABLE", f"{CATALOG}.gold.manifest")
DQ = os.environ.get("DQ_TABLE", f"{CATALOG}.dq.results")
RESULT = T.StructType([
    T.StructField("run_id", T.StringType()), T.StructField("check", T.StringType()), T.StructField("passed", T.BooleanType()),
    T.StructField("value", T.DoubleType()), T.StructField("threshold", T.DoubleType()), T.StructField("detail", T.StringType()),
    T.StructField("contract_version", T.StringType()), T.StructField("split_version", T.StringType()),
    T.StructField("manifest_snapshot", T.LongType()), T.StructField("checked_at", T.TimestampType()),
])


def file_ok(lake):
    def ok(uri, sha):
        try:
            with open(os.path.join(lake, uri), "rb") as f:
                return hashlib.sha256(f.read()).hexdigest() == sha
        except (OSError, TypeError):
            return False
    return ok


def run_checks(m, dedup, repaired, qc, pre, lake=LAKE, fractions=FRACTIONS):
    """m: manifest kèm cột silver_sha256. Trả danh sách kết quả theo thứ tự C01…C13."""
    return [C.unique_ids(m), C.no_group_leak(m), C.no_patient_leak(m), C.no_dup_group_leak(m, dedup),
            C.no_repair_key_leak(m, repaired), C.external_isolated(m), C.all_labeled(m), C.known_splits(m),
            C.single_versions(m), C.qc_poor_rate(m, qc, pre), C.label_balance(m), C.split_sizes(m, fractions),
            C.silver_files(m, file_ok(lake))]


def main():
    spark = SparkSession.builder.appName("j7-contracts").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    name = MANIFEST
    # snapshot hiện hành (tổ tiên của nhánh chính, kể cả khi đã rollback), không phải snapshot commit gần nhất
    snap = spark.sql(f"SELECT snapshot_id FROM {name}.history WHERE is_current_ancestor "
                     "ORDER BY made_current_at DESC LIMIT 1").first()[0]
    pre = spark.table(f"{CATALOG}.silver.image_preprocess")
    m = (spark.read.option("snapshot-id", snap).table(name)
         .join(pre.select(F.col("_id").alias("image_id"), "silver_sha256"), "image_id", "left").cache())
    res = run_checks(m, spark.table(f"{CATALOG}.silver.image_dedup"),
                     spark.table(f"{CATALOG}.silver.images_repaired").where("NOT is_mask"),
                     spark.table(f"{CATALOG}.silver.image_qc"), pre)
    run_id, now = uuid.uuid4().hex[:12], datetime.now(timezone.utc).replace(tzinfo=None)
    sv = m.select("split_version").distinct().first()[0]
    rows = [{**r, "run_id": run_id, "contract_version": C.CONTRACT_VERSION, "split_version": sv,
             "manifest_snapshot": snap, "checked_at": now} for r in res]
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {DQ.rsplit('.', 1)[0]}")
    df = spark.createDataFrame(rows, RESULT)
    if spark.catalog.tableExists(DQ):
        df.writeTo(DQ).append()
    else:
        df.writeTo(DQ).create()
    for r in res:
        print(f"{'ĐẠT ' if r['passed'] else 'SAI '} {r['check']:<26} {r['value']:>10.4f} (ngưỡng {r['threshold']}) {r['detail']}")
    bad = [r["check"] for r in res if not r["passed"]]
    print(json.dumps({"run_id": run_id, "manifest_snapshot": snap, "passed": not bad, "failed": bad}, ensure_ascii=False))
    spark.stop()
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
