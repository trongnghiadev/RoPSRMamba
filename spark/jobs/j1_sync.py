"""J1: đồng bộ tăng dần MongoDB `images` → Iceberg `<catalog>.bronze.images` (đề tài §6.4).

Mỗi lần chạy đọc document có `updated_at` trong (watermark, now - LAG], đẩy `$match` xuống MongoDB,
`MERGE INTO` theo `_id` (chỉ ghi đè khi bản mới hơn), rồi mới ghi watermark mới vào `sync_state`.
Cận trên lùi LAG giây để document ghi cùng lúc với lần chạy không bị bỏ sót ở lần sau. Lỗi giữa chừng:
watermark chưa đổi, lần sau đọc lại cùng khoảng, MERGE không tạo bản trùng. Giới hạn: máy ghi có đồng hồ chậm
hơn máy chạy job quá LAG thì document của nó có thể bị bỏ sót. Chưa có khóa `lock:job:J1` và `last_fence` (§6.14.1).
    spark-submit spark/jobs/j1_sync.py
"""
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

from pyspark.sql import functions as F

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.common import mongo  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
LAG = timedelta(seconds=5)
# Trường đồng bộ sang bronze: schema tường minh, labels.raw đọc thành chuỗi JSON
SCHEMA = mongo.T.StructType(mongo.IMAGES.fields + [mongo._f("source_path", mongo.S)])   # không sửa IMAGES dùng chung


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def window(state, now):
    lo = state.get("watermark") if state else None
    hi = now - LAG
    m = {"$lte": {"$date": _iso(hi)}}
    if lo is not None:
        m["$gt"] = {"$date": _iso(lo.replace(tzinfo=lo.tzinfo or timezone.utc))}
    return [{"$match": {"updated_at": m}}], hi


def merge(spark, src, table):
    """Ghi src vào bảng theo `_id`; bản trong bảng mới hơn hoặc bằng thì giữ nguyên."""
    src.createOrReplaceTempView("j1_src")
    spark.sql(f"""MERGE INTO {table} t USING j1_src s ON t._id = s._id
                  WHEN MATCHED AND s.updated_at > t.updated_at THEN UPDATE SET *
                  WHEN NOT MATCHED THEN INSERT *""")


def sync(spark, client, db=mongo.DB, table=None, now=None):
    """Trả về số document đã đọc. `client` là pymongo MongoClient (đọc/ghi sync_state)."""
    table = table or f"{CATALOG}.bronze.images"
    now = now or datetime.now(timezone.utc)
    state = client[db].sync_state.find_one({"_id": "images"})
    pipe, hi = window(state, now)
    src = mongo.read(spark, "images", pipe, SCHEMA, db=db).cache()
    n = src.count()
    run_id = f"j1-{now:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    if n:
        ns = table.rsplit(".", 1)[0]
        spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {ns}")
        if not spark.catalog.tableExists(table):
            # schema bảng cố định theo SCHEMA: thêm cột sau này phải ALTER TABLE trước khi MERGE
            src.limit(0).writeTo(table).partitionedBy(F.col("source")).create()
        merge(spark, src, table)
    src.unpersist()
    # Iceberg đã commit (hoặc không có gì để ghi): mới dời watermark
    client[db].sync_state.update_one({"_id": "images"}, {"$set": {
        "watermark": hi, "last_run_id": run_id, "last_read": n, "updated_at": datetime.now(timezone.utc),
        "note": f"đồng bộ tới {table}"}}, upsert=True)
    return n


def main():
    from pymongo import MongoClient
    spark = mongo.session("j1-sync")
    spark.sparkContext.setLogLevel("ERROR")
    n = sync(spark, MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")))
    name = f"{CATALOG}.bronze.images"
    rows = spark.table(name).count() if spark.catalog.tableExists(name) else 0
    print(f"J1: đọc {n} document; bronze.images {rows} dòng")
    spark.stop()


if __name__ == "__main__":
    main()
