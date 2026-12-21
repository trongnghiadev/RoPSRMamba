"""Dữ liệu nhân bản CHỈ DÙNG ĐO HIỆU NĂNG (đề tài §7.1 E3, E10): ảnh được chép k lần, `_id` thêm hậu tố
`-r{k}`, đánh dấu `bench_only: true`. Không dùng cho thống kê hay huấn luyện.

    python3 -m experiments.make_scaled 1 10
-> MongoDB rop_bench.images_{s}x (chép phía máy chủ bằng $merge) và work/bench/images_{s}x.parquet
   (bản Parquet "đã đồng bộ" của cùng collection, xuất bằng Spark để so đọc Mongo với đọc Parquet).
"""
import os
import sys

from pymongo import MongoClient

from spark.common.mongo import IMAGES, read, session

URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")


def build_mongo(cl, s):
    dst = cl.rop_bench[f"images_{s}x"]
    dst.drop()
    for k in range(s):
        cl.rop_ops.images.aggregate([
            {"$addFields": {"_id": {"$concat": ["$_id", f"-r{k}"]}, "bench_only": True, "bench_replica": k}},
            {"$merge": {"into": {"db": "rop_bench", "coll": f"images_{s}x"}}}])
    dst.create_index([("source", 1), ("status", 1)])
    return dst.count_documents({})


def main(scales):
    cl = MongoClient(URI)
    spark = session("make-scaled")
    spark.sparkContext.setLogLevel("ERROR")
    os.makedirs("work/bench", exist_ok=True)
    for s in scales:
        n = build_mongo(cl, s)
        df = (spark.read.format("mongodb").option("database", "rop_bench").option("collection", f"images_{s}x")
              .schema(IMAGES).load())
        df.write.mode("overwrite").parquet(f"work/bench/images_{s}x.parquet")
        print(f"{s}x: MongoDB {n} document, Parquet {spark.read.parquet(f'work/bench/images_{s}x.parquet').count()} dòng")
    spark.stop()


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [1, 10])
