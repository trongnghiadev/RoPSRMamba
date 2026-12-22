"""J4: khử trùng gần đúng 3 tầng, ghi `<catalog>.silver.dup_pairs` và `<catalog>.silver.image_dedup`.

1. SHA256: ảnh trùng tuyệt đối đã gộp khi nạp (`_id` = sha256, các key khác nằm ở `also_seen_at`).
2. pHash 64 bit + LSH: chia 8 băng × 8 bit; hai ảnh chung ít nhất một băng là ứng viên, giữ cặp có khoảng cách
   Hamming ≤ MAX_HAMMING. Với 8 băng, mọi cặp lệch ≤ 7 bit chắc chắn chung một băng (nguyên lý chuồng bồ câu);
   cặp lệch 8–10 bit chỉ được giữ khi tình cờ chung một băng. pHash lấy ngưỡng trung vị nên khoảng cách luôn chẵn.
3. Xác nhận bằng tương quan mạch máu vùng trung tâm (spark/dedup/features.py) ≥ MIN_CORR.
   Có `silver.embeddings` (backbone EMB_BACKBONE, ảnh EMB_PV) thì ghi thêm `emb_cos`: cosine của embedding đã trừ vector trung
   bình của mọi ảnh rồi chuẩn hóa lại (chưa trừ thì cặp bất kỳ đã ~0,93). Chỉ để tham khảo và cho E2, không dùng để
   quyết định trùng: trên 200 cặp gán tay, embedding không tách được trùng với không trùng (experiments/e2_embedding.py).
Cặp đã xác nhận gom thành `dup_group` bằng thành phần liên thông (lan truyền nhãn nhỏ nhất trên DataFrame;
GraphFrames chưa có trong image). Mã nhóm: "dg_" + 12 ký tự đầu của `_id` nhỏ nhất trong nhóm (như seed).
Prototype đọc tệp gốc ở RAW_DIR như J3.
    spark-submit spark/jobs/j4_dedup.py
"""
import os
import sys

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.dedup.features import FEATURE_VERSION, features  # noqa: E402
from spark.qc.paths import local_path  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
RAW = os.environ.get("RAW_DIR", "data/raw")
BANDS, BAND_BITS = 8, 8
MAX_HAMMING = 10
MIN_CORR = 0.8                                                 # khảo sát: cặp trùng ≥ 0,82, không trùng ≤ 0,3
EMB_BACKBONE = os.environ.get("EMB_BACKBONE", "resnet34.a1_in1k")
EMB_PV = os.environ.get("EMB_PV", "pv-0.1")                    # preprocess_version của ảnh đã tính embedding
FEAT = T.StructType([T.StructField("_id", T.StringType()), T.StructField("source", T.StringType()),
                     T.StructField("phash", T.LongType()), T.StructField("desc", T.BinaryType()),
                     T.StructField("file_missing", T.BooleanType())])


def _feature_batches(raw):
    def run(it):
        for pdf in it:
            rows = []
            for i, src, sp in zip(pdf["_id"], pdf["source"], pdf["source_path"]):
                missing = False
                try:
                    with open(local_path(raw, src, sp), "rb") as f:
                        ph, d = features(f.read())
                except OSError:
                    ph, d, missing = None, None, True
                rows.append({"_id": i, "source": src, "phash": ph, "desc": d, "file_missing": missing})
            yield pd.DataFrame(rows, columns=FEAT.fieldNames())
    return run


def image_features(images, raw=RAW, partitions=16):
    src = images.select("_id", "source", "source_path").repartition(partitions, "_id")
    return src.mapInPandas(_feature_batches(raw), FEAT)


def candidates(feat, max_hamming=MAX_HAMMING):
    """Cặp (a < b) chung ít nhất một băng LSH và lệch ≤ max_hamming bit."""
    f = feat.where("phash IS NOT NULL").select("_id", "phash")
    mask = (1 << BAND_BITS) - 1
    bands = f.select("_id", "phash", F.explode(F.array(*[
        F.struct(F.lit(k).alias("band"), F.shiftrightunsigned("phash", k * BAND_BITS).bitwiseAND(mask).alias("v"))
        for k in range(BANDS)])).alias("b")).select("_id", "phash", "b.band", "b.v")
    a, b = bands.alias("a"), bands.alias("b")
    pairs = (a.join(b, (F.col("a.band") == F.col("b.band")) & (F.col("a.v") == F.col("b.v"))
                    & (F.col("a._id") < F.col("b._id")))
             .select(F.col("a._id").alias("a"), F.col("b._id").alias("b"),
                     F.bit_count(F.col("a.phash").bitwiseXOR(F.col("b.phash"))).alias("hamming"))
             .dropDuplicates(["a", "b"]))
    return pairs.where(F.col("hamming") <= max_hamming)


def verify(feat, cand, min_corr=MIN_CORR):
    d = feat.select("_id", "source", "desc")
    j = (cand.join(d.select(F.col("_id").alias("a"), F.col("source").alias("source_a"), F.col("desc").alias("da")), "a")
             .join(d.select(F.col("_id").alias("b"), F.col("source").alias("source_b"), F.col("desc").alias("db")), "b"))

    @F.pandas_udf(T.DoubleType())
    def dot(x: pd.Series, y: pd.Series) -> pd.Series:
        return pd.Series([float(np.frombuffer(p, np.float16).astype(np.float32) @ np.frombuffer(q, np.float16).astype(np.float32))
                          for p, q in zip(x, y)])

    return (j.withColumn("vessel_corr", dot("da", "db")).drop("da", "db")
             .withColumn("is_dup", F.col("vessel_corr") >= min_corr)
             .select("a", "b", "source_a", "source_b", "hamming", "vessel_corr", "is_dup"))


def centered(vecs):
    """Ma trận n × d → trừ vector trung bình, chuẩn hóa L2 từng dòng (float32)."""
    v = np.asarray(vecs, np.float32)
    c = v - v.mean(0)
    return c / np.maximum(np.linalg.norm(c, axis=1, keepdims=True), 1e-12)


def embedding_cos(spark, pairs, table, backbone=EMB_BACKBONE, pv=EMB_PV):
    """Thêm cột emb_cos (embedding trừ trung bình) cho cặp (a, b); không có bảng/backbone thì để null."""
    if not spark.catalog.tableExists(table):
        return pairs.withColumn("emb_cos", F.lit(None).cast("double"))
    e = (spark.table(table).where((F.col("backbone_version") == backbone) & (F.col("preprocess_version") == pv))
         .select("image_id", "vec").toPandas())
    if e.empty:
        return pairs.withColumn("emb_cos", F.lit(None).cast("double"))
    c = centered(np.stack(e["vec"].values))
    ev = spark.createDataFrame(pd.DataFrame({"image_id": e["image_id"], "cv": [r.tobytes() for r in c]}))
    j = (pairs.join(ev.select(F.col("image_id").alias("a"), F.col("cv").alias("ca")), "a", "left")
              .join(ev.select(F.col("image_id").alias("b"), F.col("cv").alias("cb")), "b", "left"))

    @F.pandas_udf(T.DoubleType())
    def dot(x: pd.Series, y: pd.Series) -> pd.Series:
        return pd.Series([None if p is None or q is None else
                          float(np.frombuffer(p, np.float32) @ np.frombuffer(q, np.float32)) for p, q in zip(x, y)])

    return j.withColumn("emb_cos", dot("ca", "cb")).drop("ca", "cb")


def components(edges, max_iter=30):
    """Thành phần liên thông trên cạnh (a, b): mỗi đỉnh nhận nhãn = `_id` nhỏ nhất đến được."""
    e = edges.select("a", "b").union(edges.select(F.col("b").alias("a"), F.col("a").alias("b"))).cache()
    lab = e.select(F.col("a").alias("v")).distinct().withColumn("c", F.col("v")).cache()
    for _ in range(max_iter):
        nb = e.join(lab.withColumnRenamed("v", "b"), "b").groupBy("a").agg(F.min("c").alias("m"))
        new = (lab.join(nb.withColumnRenamed("a", "v"), "v", "left")
                  .select("v", F.least("c", F.coalesce("m", "c")).alias("c")).cache())
        changed = new.join(lab.withColumnRenamed("c", "old"), "v").where("c <> old").count()
        lab.unpersist()
        lab = new.localCheckpoint()
        if changed == 0:
            return lab.withColumnRenamed("v", "_id").withColumn("dup_group", F.concat(F.lit("dg_"), F.substring("c", 1, 12))).drop("c")
    raise RuntimeError(f"thành phần liên thông chưa hội tụ sau {max_iter} vòng")


def build(spark, images, raw=RAW, partitions=16):
    feat = image_features(images, raw, partitions).cache()
    pairs = verify(feat, candidates(feat))
    pairs = embedding_cos(spark, pairs, f"{CATALOG}.silver.embeddings") \
        .select("a", "b", "source_a", "source_b", "hamming", "vessel_corr", "emb_cos", "is_dup").cache()
    groups = components(pairs.where("is_dup"))
    dedup = (feat.select("_id", "source", "phash", F.col("phash").isNull().alias("feature_failed"), "file_missing")
             .join(groups, "_id", "left").withColumn("feature_version", F.lit(FEATURE_VERSION)))
    return pairs, dedup


def main():
    spark = SparkSession.builder.appName("j4-dedup").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    pairs, dedup = build(spark, spark.table(f"{CATALOG}.bronze.images"))
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG}.silver")
    pairs.writeTo(f"{CATALOG}.silver.dup_pairs").createOrReplace()
    dedup.writeTo(f"{CATALOG}.silver.image_dedup").createOrReplace()
    p, d = spark.table(f"{CATALOG}.silver.dup_pairs"), spark.table(f"{CATALOG}.silver.image_dedup")
    print("ứng viên pHash:", p.count(), "; xác nhận:", p.where("is_dup").count(),
          "; ảnh trong nhóm:", d.where("dup_group IS NOT NULL").count(),
          "; số nhóm:", d.select("dup_group").where("dup_group IS NOT NULL").distinct().count(),
          "; lỗi đặc trưng:", d.where("feature_failed").count(), "; thiếu tệp:", d.where("file_missing").count(),
          "; cặp có emb_cos:", p.where("emb_cos IS NOT NULL").count())
    spark.stop()


if __name__ == "__main__":
    main()
