"""Ghi ngược trường tóm tắt `dup_summary` về `images` (đề tài §6.11, mục "Ghi ngược").

Chỉ ghi document có giá trị thay đổi, nên chạy lại lần hai không đổi document nào (idempotent).
    spark-submit spark/queries/write_back.py
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from pyspark.sql import functions as F  # noqa: E402
from pyspark.sql import types as T  # noqa: E402

from spark.common import mongo  # noqa: E402
from spark.queries import queries as Q  # noqa: E402

SUMMARY = T.StructType([T.StructField("group_size", T.IntegerType()), T.StructField("n_sources", T.IntegerType()),
                        T.StructField("n_patients", T.IntegerType()), T.StructField("label_conflict", T.BooleanType())])


def main():
    spark = mongo.session("rop-write-back")
    spark.sparkContext.setLogLevel("ERROR")
    img = Q.images(spark)
    u = "labels.unified"
    groups = (img.where(F.col("dup_group").isNotNull()).groupBy("dup_group")
              .agg(F.count("*").cast("int").alias("group_size"),
                   F.countDistinct("source").cast("int").alias("n_sources"),
                   F.countDistinct("patient_key").cast("int").alias("n_patients"),
                   # chỉ so ảnh có nhãn: ảnh phân đoạn HVDROPDB (không nhãn) cùng nhóm với ảnh phân loại không phải mâu thuẫn
                   (F.size(F.collect_set(F.when(F.col(f"{u}.rop_binary").isNotNull(),
                                                F.to_json(F.struct(F.col(f"{u}.rop_binary"), F.col(f"{u}.rop_stage"),
                                                                   F.col(f"{u}.treated")))))) > 1).alias("label_conflict")))
    new = (img.select("_id", "dup_group").join(groups, "dup_group")
           .select("_id", F.struct("group_size", "n_sources", "n_patients", "label_conflict").alias("dup_summary")))
    cur_schema = T.StructType([T.StructField("_id", T.StringType()), T.StructField("dup_summary", SUMMARY)])
    cur = mongo.read(spark, "images", [{"$match": {"dup_group": {"$ne": None}}}, {"$project": {"dup_summary": 1}}],
                     cur_schema).withColumnRenamed("dup_summary", "old")
    changed = (new.join(cur, "_id", "left")
               .where(F.col("old").isNull() | (F.to_json("old") != F.to_json("dup_summary")))
               # updated_at đổi theo để đồng bộ tăng dần (J1, theo updated_at) nhận ra thay đổi
               .select("_id", "dup_summary", F.current_timestamp().alias("updated_at")).cache())
    n = changed.count()
    if n:
        mongo.update(changed, "images")
    print(f"dup_summary: {new.count()} ảnh trong nhóm trùng, ghi {n} document thay đổi")
    spark.stop()


if __name__ == "__main__":
    main()
