"""Ghi ngược `split` của J6 (`<catalog>.gold.manifest`, `gold.split_excluded`) về MongoDB `images` (đề tài §6.4 bước 5).

- `split` ∈ train/val/test/test_external, hoặc null cho ảnh bị loại khỏi mọi split (lý do ở `gold.split_excluded`);
  kèm `split_version` để biết cách chia nào. Ảnh không có trong cả hai bảng là lỗi (J1/J6 chưa chạy lại) → dừng.
- Chỉ ghi document có `split` hoặc `split_version` đổi; chạy lại lần hai không ghi gì. Mỗi lệnh lọc theo giá trị cũ
  đọc được: document đổi trong lúc chạy thì bỏ qua và báo số lượng, không ghi đè.
- `updated_at` đổi theo để J1 nhận ra thay đổi; chạy tuần tự, không chen J1 (như j4_write_back). Lần ghi đầu (hoặc khi
  đổi `split_version`) làm J1 lần sau đọc lại mọi ảnh; bronze không có cột split (split lấy từ gold.manifest).
- Ghi bằng pymongo với điều kiện theo giá trị cũ thay vì connector ở chế độ update như đề tài §6.4 mô tả: connector
  không lọc được theo giá trị cũ nên không phát hiện được thay đổi đồng thời (cùng cách với j4_write_back).
Thứ tự chạy: J6 → j6_write_back → J1.
    spark-submit spark/jobs/j6_write_back.py
"""
import os
import sys
from datetime import datetime, timezone

from pymongo import MongoClient, UpdateOne

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

CATALOG = os.environ.get("ROP_CATALOG", "local")
SPLITS = ("train", "val", "test", "test_external")


def target(manifest, excluded, version):
    """manifest: {_id: split}, excluded: tập _id bị loại → {_id: (split, split_version)}."""
    both = set(manifest) & set(excluded)
    if both:
        raise SystemExit(f"{len(both)} ảnh vừa có split vừa bị loại; chạy lại J6")
    bad = {s for s in manifest.values() if s not in SPLITS}
    if bad:
        raise SystemExit(f"split lạ: {sorted(bad)}")
    return {**{i: (s, version) for i, s in manifest.items()}, **{i: (None, version) for i in excluded}}


def plan(new, old):
    """new, old: {_id: (split, split_version)} → [(_id, cũ, mới)] cho ảnh đổi; khác tập ảnh là lỗi."""
    if set(new) != set(old):
        raise SystemExit(f"tập ảnh khác nhau: {len(set(old) - set(new))} ảnh chỉ có trên MongoDB, "
                         f"{len(set(new) - set(old))} ảnh chỉ có ở J6; chạy lại J1 rồi J6")
    return sorted((i, old[i], new[i]) for i in new if new[i] != old[i])


def apply(db, changes, now, batch=500):
    done = 0
    for k in range(0, len(changes), batch):
        ops = [UpdateOne({"_id": i, "split": o[0], "split_version": o[1]},
                         {"$set": {"split": n[0], "split_version": n[1], "updated_at": now}})
               for i, o, n in changes[k:k + batch]]
        done += db.images.bulk_write(ops, ordered=False).modified_count
    return done, len(changes) - done


def run(db, manifest, excluded, version):
    new = target(manifest, excluded, version)
    old = {d["_id"]: (d.get("split"), d.get("split_version")) for d in db.images.find({}, {"split": 1, "split_version": 1})}
    changes = plan(new, old)
    done, skipped = apply(db, changes, datetime.now(timezone.utc)) if changes else (0, 0)
    by = {}
    for _, _, n in changes:
        by[n[0]] = by.get(n[0], 0) + 1
    return {"changed": len(changes), "written": done, "skipped": skipped, "by_split": by}


def main():
    from pyspark.sql import SparkSession

    from spark.common import mongo
    spark = SparkSession.builder.appName("j6-write-back").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    m = spark.table(f"{CATALOG}.gold.manifest").select("image_id", "split", "split_version").collect()
    ex = {r.image_id for r in spark.table(f"{CATALOG}.gold.split_excluded").select("image_id").collect()}
    spark.stop()
    versions = {r.split_version for r in m}
    if len(versions) != 1:
        raise SystemExit(f"manifest có nhiều split_version: {sorted(versions)}")
    uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
    with MongoClient(uri) as cl:
        s = run(cl[mongo.DB], {r.image_id: r.split for r in m}, ex, versions.pop())
    print(f"split: {s['changed']} ảnh đổi {s['by_split']}; đã ghi {s['written']}, bỏ qua vì đổi trong lúc chạy {s['skipped']}")


if __name__ == "__main__":
    main()
