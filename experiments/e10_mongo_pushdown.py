"""E10 (đề tài §7.1): truy vấn MongoDB bằng PySpark, ba cách đọc, ở 1× và 10×.

  pushdown     : $match/$project chạy trên MongoDB, Spark chỉ nhận document và trường cần
  spark_filter : kéo cả collection (đủ schema) về Spark rồi mới lọc
  parquet      : đọc bản Parquet đã đồng bộ của cùng collection (vai Iceberg silver)

Ba truy vấn (giống Q1, Q2, Q5 nhưng có bộ lọc chọn lọc):
  e10a: ảnh dùng được của Shenzhen và ROP-VL, đếm theo nguồn
  e10b: ảnh dùng được, đếm theo nguồn × rop_binary
  e10c: ảnh dùng được có ghi thiết bị, trung vị độ nét theo thiết bị
Kết quả ba cách phải giống nhau (cột `check`). Cần chạy trước: python3 -m experiments.make_scaled 1 10

    python3 -m experiments.e10_mongo_pushdown [1 10]
"""
import sys

from pymongo import MongoClient
from pyspark.sql import functions as F

from experiments.bench import Bench, print_table
from spark.common.mongo import IMAGES, read, session

QUERIES = {
    "e10a": dict(match={"status": "ingested", "source": {"$in": ["shenzhen", "rop_vl"]}}, fields=["source"],
                 spark=lambda df: df.where((F.col("status") == "ingested") & F.col("source").isin("shenzhen", "rop_vl")),
                 agg=lambda df: df.groupBy("source").count()),
    "e10b": dict(match={"status": "ingested"}, fields=["source", "labels.unified.rop_binary"],
                 spark=lambda df: df.where(F.col("status") == "ingested"),
                 agg=lambda df: df.groupBy("source", F.col("labels.unified.rop_binary").alias("rop")).count()),
    "e10c": dict(match={"status": "ingested", "device": {"$ne": None}}, fields=["device", "qc.blur_lapvar"],
                 spark=lambda df: df.where((F.col("status") == "ingested") & F.col("device").isNotNull()),
                 agg=lambda df: df.groupBy("device").agg(F.expr("percentile(qc.blur_lapvar, 0.5)").alias("med"))),
}


def signature(rows):
    return str(sorted(repr(tuple(round(v, 6) if isinstance(v, float) else v for v in r)) for r in rows))


def main(scales):
    spark = session("e10")
    spark.sparkContext.setLogLevel("ERROR")
    cl = MongoClient(__import__("os").environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))
    for s in scales:
        coll = f"images_{s}x"
        total = cl.rop_bench[coll].estimated_document_count()
        b = Bench("E10", f"{s}x", note="dữ liệu nhân bản chỉ dùng đo; Mongo và Spark cùng máy (docker)")
        for q, d in QUERIES.items():
            pipe = [{"$match": d["match"]}, {"$project": {"_id": 0, **{f: 1 for f in d["fields"]}}}]
            matched = cl.rop_bench[coll].count_documents(d["match"])
            sigs = {}

            def run(kind):
                if kind == "pushdown":
                    df = read(spark, coll, pipeline=pipe, schema=IMAGES, db="rop_bench")
                    out, docs = d["agg"](df).collect(), matched
                elif kind == "spark_filter":
                    df = read(spark, coll, schema=IMAGES, db="rop_bench")
                    out, docs = d["agg"](d["spark"](df)).collect(), total
                else:
                    df = spark.read.parquet(f"work/bench/{coll}.parquet")
                    out, docs = d["agg"](d["spark"](df)).collect(), 0
                sigs[kind] = signature(out)
                return {"mongo_docs": docs, "rows_out": len(out)}
            for kind in ("pushdown", "spark_filter", "parquet"):
                b.measure(f"{q}:{kind}", lambda k=kind: run(k), query=q)
            same = len(set(sigs.values())) == 1
            for kind in ("pushdown", "spark_filter", "parquet"):
                b.tag(f"{q}:{kind}", check="giống" if same else "KHÁC")
        print(f"\n== E10 {s}x ({total} document)")
        print_table(b.summary())
    spark.stop()


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [1, 10])
