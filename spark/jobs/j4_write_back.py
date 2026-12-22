"""Ghi ngược `dup_group` của J4 (`<catalog>.silver.image_dedup`) về MongoDB `images` và `image_vectors`.

- Chỉ ghi document có `dup_group` đổi; chạy lại lần hai không ghi gì (idempotent).
- Mỗi lệnh cập nhật lọc theo `_id` và `dup_group` cũ đọc được: nếu document đã bị đổi trong lúc chạy thì bỏ qua
  và báo số bị bỏ qua, không ghi đè.
- Ảnh rời khỏi nhóm: `dup_group` = null và bỏ `dup_summary` (spark/queries/write_back.py tính lại cho ảnh còn trong nhóm).
- `image_vectors` được đối chiếu lại với `images` sau mỗi lần chạy, nên lần ghi vector hỏng giữa chừng sẽ được sửa ở
  lần chạy sau.
- `updated_at` đổi theo để J1 (đồng bộ theo `updated_at`) nhận ra thay đổi. Chạy tuần tự, không chạy J1 xen giữa:
  `updated_at` lấy một lần cho cả lượt ghi, J1 chạy chen có thể dời watermark qua các lô ghi sau.
- Dừng nếu tập ảnh trên MongoDB và trong `image_dedup` khác nhau (J1, J4 chưa chạy lại).
Thứ tự chạy: J4 → j4_write_back → write_back (dup_summary) → J1.
    spark-submit spark/jobs/j4_write_back.py
"""
import os
import sys
from datetime import datetime, timezone

from pymongo import MongoClient, UpdateOne

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

CATALOG = os.environ.get("ROP_CATALOG", "local")


def plan(new, old):
    """new, old: {_id: dup_group}. Trả về [(_id, cũ, mới)] cho ảnh có dup_group đổi; khác tập ảnh là lỗi."""
    if set(new) != set(old):
        raise SystemExit(f"tập ảnh khác nhau: {len(set(old) - set(new))} ảnh chỉ có trên MongoDB, "
                         f"{len(set(new) - set(old))} ảnh chỉ có trong image_dedup; chạy lại J1 rồi J4")
    return sorted((i, old[i], new[i]) for i in new if new[i] != old[i])


def apply(db, changes, now, batch=500):
    """Ghi `images` theo lô; trả về (số ảnh đã ghi, số bị bỏ qua vì đổi trong lúc chạy)."""
    done = 0
    for k in range(0, len(changes), batch):
        part = changes[k:k + batch]
        ops = [UpdateOne({"_id": i, "dup_group": o},
                         {"$set": {"dup_group": n, "updated_at": now}} if n is not None else
                         {"$set": {"dup_group": None, "updated_at": now}, "$unset": {"dup_summary": ""}})
               for i, o, n in part]
        r = db.images.bulk_write(ops, ordered=False)
        done += r.modified_count
    return done, len(changes) - done


def sync_vectors(db, now, batch=500):
    """image_vectors.dup_group := images.dup_group cho mọi ảnh lệch (lọc tìm ca tương tự dùng trường này)."""
    img = {d["_id"]: d.get("dup_group") for d in db.images.find({}, {"dup_group": 1})}
    ops = [UpdateOne({"_id": d["_id"], "dup_group": d.get("dup_group")},
                     {"$set": {"dup_group": img[d["_id"]], "updated_at": now}})
           for d in db.image_vectors.find({}, {"dup_group": 1})
           if d["_id"] in img and d.get("dup_group") != img[d["_id"]]]
    n = 0
    for k in range(0, len(ops), batch):
        n += db.image_vectors.bulk_write(ops[k:k + batch], ordered=False).modified_count
    return n


def run(spark, db, table):
    new = {r["_id"]: r["dup_group"] for r in spark.table(table).select("_id", "dup_group").collect()}
    old = {d["_id"]: d.get("dup_group") for d in db.images.find({}, {"dup_group": 1})}
    changes = plan(new, old)
    now = datetime.now(timezone.utc)
    done, skipped = apply(db, changes, now) if changes else (0, 0)
    return {"changed": len(changes), "written": done, "skipped": skipped, "vectors": sync_vectors(db, now),
            "joined": sum(1 for _, o, n in changes if o is None), "left": sum(1 for _, o, n in changes if n is None),
            "regrouped": sum(1 for _, o, n in changes if o is not None and n is not None)}


def main():
    from pyspark.sql import SparkSession

    from spark.common import mongo
    spark = SparkSession.builder.appName("j4-write-back").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
    with MongoClient(uri) as cl:
        s = run(spark, cl[mongo.DB], f"{CATALOG}.silver.image_dedup")
    print(f"dup_group: {s['changed']} ảnh đổi (vào nhóm {s['joined']}, rời nhóm {s['left']}, đổi nhóm {s['regrouped']}); "
          f"đã ghi {s['written']}, bỏ qua vì đổi trong lúc chạy {s['skipped']}; image_vectors sửa {s['vectors']}")
    spark.stop()


if __name__ == "__main__":
    main()
