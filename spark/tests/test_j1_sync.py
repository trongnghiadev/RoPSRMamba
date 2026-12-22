"""J1 trên một database thử (chép 40 document images từ rop_ops): lần 1 đọc 40, lần 2 đọc 0,
sửa 1 document → lần 3 đọc đúng 1 và bronze có giá trị mới, không có dòng trùng."""
import os
from datetime import datetime, timedelta, timezone

import pytest

pymongo = pytest.importorskip("pymongo")
pytest.importorskip("pyspark")

URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
DB = "rop_test_j1"
TABLE = "local.test_j1.images"


@pytest.fixture(scope="module")
def env():
    from spark.common import mongo
    cl = pymongo.MongoClient(URI, serverSelectionTimeoutMS=2000)
    try:
        cl.admin.command("ping")
    except Exception:
        pytest.skip("MongoDB không kết nối được")
    docs = list(cl[mongo.DB].images.find({}, limit=40))
    if len(docs) < 40:
        pytest.skip("chưa nạp dump")
    cl.drop_database(DB)
    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    for i, d in enumerate(docs):
        d["updated_at"] = t0 + timedelta(minutes=i)
    cl[DB].images.insert_many(docs)
    spark = mongo.session("test-j1")
    spark.sparkContext.setLogLevel("ERROR")
    spark.sql(f"DROP TABLE IF EXISTS {TABLE}")
    yield spark, cl, docs
    spark.sql(f"DROP TABLE IF EXISTS {TABLE}")
    spark.sql("DROP NAMESPACE IF EXISTS local.test_j1")
    cl.drop_database(DB)
    spark.stop()


def test_incremental(env):
    from spark.jobs.j1_sync import sync
    spark, cl, docs = env
    now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    assert sync(spark, cl, db=DB, table=TABLE, now=now) == 40
    assert sync(spark, cl, db=DB, table=TABLE, now=now + timedelta(minutes=1)) == 0
    target = docs[7]["_id"]
    cl[DB].images.update_one({"_id": target}, {"$set": {"status": "quarantined",
                                                        "updated_at": now + timedelta(minutes=2)}})
    assert sync(spark, cl, db=DB, table=TABLE, now=now + timedelta(minutes=3)) == 1
    t = spark.table(TABLE)
    assert t.count() == 40 and t.select("_id").distinct().count() == 40
    assert t.where(f"_id = '{target}'").first().status == "quarantined"
    st = cl[DB].sync_state.find_one({"_id": "images"})
    assert st["last_read"] == 1 and st["watermark"].replace(tzinfo=timezone.utc) == now + timedelta(minutes=3, seconds=-5)


def test_document_inside_lag_waits_for_next_run(env):
    """Document ghi trong LAG giây cuối của lần chạy không bị bỏ: lần sau mới đọc."""
    from spark.jobs.j1_sync import sync
    spark, cl, docs = env
    now = datetime(2026, 12, 22, 13, tzinfo=timezone.utc)
    sync(spark, cl, db=DB, table=TABLE, now=now)
    cl[DB].images.update_one({"_id": docs[3]["_id"]}, {"$set": {"updated_at": now + timedelta(seconds=58)}})
    assert sync(spark, cl, db=DB, table=TABLE, now=now + timedelta(seconds=60)) == 0     # còn trong LAG
    assert sync(spark, cl, db=DB, table=TABLE, now=now + timedelta(seconds=70)) == 1


def test_older_source_does_not_overwrite(env):
    """Bronze đang có bản mới hơn thì document cũ đọc lại (ví dụ chạy lại một khoảng) không ghi đè."""
    from pyspark.sql import functions as F
    from spark.common import mongo
    from spark.jobs.j1_sync import SCHEMA, merge
    spark, cl, docs = env
    tid = docs[5]["_id"]
    cur = spark.table(TABLE).where(f"_id = '{tid}'").first()
    old = (mongo.read(spark, "images", [{"$match": {"_id": tid}}], SCHEMA, db=DB)
           .withColumn("status", F.lit("old"))
           .withColumn("updated_at", F.lit(cur.updated_at) - F.expr("INTERVAL 1 DAY")))
    merge(spark, old, TABLE)
    assert spark.table(TABLE).where(f"_id = '{tid}'").first().status == cur.status
    merge(spark, old.withColumn("updated_at", F.lit(cur.updated_at)), TABLE)      # bằng thời gian: cũng giữ nguyên
    assert spark.table(TABLE).where(f"_id = '{tid}'").first().status == cur.status
