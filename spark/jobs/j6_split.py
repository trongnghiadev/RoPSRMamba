"""J6: chia train/val/test theo nhóm (đề tài §6.3 `J6_split`), ghi `<catalog>.gold.manifest`.

Nhóm = thành phần liên thông trên đồ thị hai phía ảnh – khóa nhóm, với các khóa:
- `gk:` khóa bệnh nhân sau sửa dữ liệu (`silver.images_repaired.group_key`: mã bệnh nhân, cặp nghi sinh đôi R11 gộp
  chung, HVDROPDB không có mã thì theo ảnh R12). Nối theo `patient_key` của bronze (= `nguồn:mã`), nên cả ảnh không khớp
  sha256 với bảng sửa (bản có chữ in đè của Ostrava, R08) cũng nhận khóa sinh đôi; không có thì theo sha256, rồi theo ảnh.
- `dg:` `dup_group` của J4 (`silver.image_dedup`): ảnh trùng giữa các nguồn/bệnh nhân vào cùng nhóm.
Đồ thị gồm mọi ảnh bronze (cả ảnh không nhãn), để ảnh không dùng được vẫn nối các nhóm với nhau.

Ảnh dùng được: bronze `status = ingested`, không bị cách ly ở bảng sửa, có `labels.unified.rop_binary`, có ảnh silver (J5).
Ảnh khác ghi vào `<catalog>.gold.split_excluded` kèm lý do; ảnh nguồn khác nằm chung nhóm với nguồn test ngoài cũng bị
loại (`linked_to_external`) để test ngoài không rò vào train.

Tham số (biến môi trường): EXTERNAL_SOURCE (mặc định shenzhen), SPLIT_SEED (mặc định 20261223).
    spark-submit spark/jobs/j6_split.py
"""
import os
import sys

from pyspark.sql import SparkSession, Window, functions as F

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.jobs.j4_dedup import components  # noqa: E402
from spark.split.assign import FRACTIONS, SPLIT_VERSION, assign  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
EXTERNAL = os.environ.get("EXTERNAL_SOURCE", "shenzhen")
SEED = int(os.environ.get("SPLIT_SEED", "20261223"))


def image_table(spark, c=CATALOG):
    b = spark.table(f"{c}.bronze.images").select(
        "_id", "source", "patient_key", "status", F.col("labels.unified.rop_binary").alias("rop_binary"),
        F.col("labels.unified.rop_stage").alias("rop_stage"), "device", "eye")
    rep = spark.table(f"{c}.silver.images_repaired").where("NOT is_mask")
    by_sha = rep.groupBy(F.col("sha256").alias("_id")).agg(
        F.array_sort(F.collect_set("group_key")).alias("gk_sha_all"), F.max(F.col("status") == "excluded").alias("rep_excluded"),
        F.max(F.when(F.col("status") == "excluded", F.col("exclude_reason"))).alias("rep_reason"))
    by_patient = (rep.where("patient_raw IS NOT NULL")
                  .select(F.concat_ws(":", "source", "patient_raw").alias("patient_key"), "group_key")
                  .groupBy("patient_key").agg(F.min("group_key").alias("gk_patient")))
    dedup = spark.table(f"{c}.silver.image_dedup").select("_id", "dup_group")
    pre = spark.table(f"{c}.silver.image_preprocess").select("_id", "silver_uri", "preprocess_version")
    return (b.join(by_sha, "_id", "left").join(by_patient, "patient_key", "left").join(dedup, "_id", "left")
             .join(pre, "_id", "left")
             .withColumn("group_key", F.coalesce("gk_patient", F.element_at("gk_sha_all", 1), F.concat(F.lit("img:"), "_id"))))


def reasons(df, external):
    r = (F.when(~F.col("status").eqNullSafe("ingested"), F.concat(F.lit("status:"), F.coalesce("status", F.lit("?"))))
          .when(F.coalesce("rep_excluded", F.lit(False)), F.concat(F.lit("repair:"), F.coalesce("rep_reason", F.lit("?"))))
          .when(F.col("rop_binary").isNull(), F.lit("no_rop_binary"))
          .when(F.col("silver_uri").isNull(), F.lit("no_silver"))
          .when(F.col("has_external") & (F.col("source") != external), F.lit("linked_to_external")))
    return df.withColumn("exclude_reason", r)


def build(spark, external=EXTERNAL, seed=SEED, c=CATALOG):
    img = image_table(spark, c)
    # cạnh ảnh – khóa: khóa bệnh nhân, mọi group_key của cùng sha256 (một tệp có ở hai bệnh nhân), dup_group J4
    edges = (img.select(F.col("_id").alias("a"), F.concat(F.lit("gk:"), "group_key").alias("b"))
             .union(img.where("gk_sha_all IS NOT NULL").select(F.col("_id").alias("a"), F.explode("gk_sha_all").alias("k"))
                    .select("a", F.concat(F.lit("gk:"), "k").alias("b")))
             .union(img.where("dup_group IS NOT NULL").select(F.col("_id").alias("a"), F.concat(F.lit("dg:"), "dup_group").alias("b")))
             .distinct())
    comp = (components(edges).where(~F.col("_id").startswith("gk:") & ~F.col("_id").startswith("dg:"))
            .withColumnRenamed("dup_group", "label"))
    # tên nhóm theo ảnh có _id nhỏ nhất trong nhóm (chỉ đỉnh ảnh), không phụ thuộc tên khóa
    name = comp.groupBy("label").agg(F.concat(F.lit("sg_"), F.substring(F.min("_id"), 1, 12)).alias("split_group"))
    comp = comp.join(name, "label").select("_id", "split_group")
    img = img.join(comp, "_id", "left").withColumn("split_group", F.coalesce("split_group", F.concat(F.lit("sg_"), F.substring("_id", 1, 12))))
    ext = img.groupBy("split_group").agg(F.max(F.col("source") == external).alias("has_external"))
    img = reasons(img.join(ext, "split_group"), external).cache()
    usable = img.where("exclude_reason IS NULL")
    g = (usable.groupBy("split_group", "source").agg(F.count("*").alias("n_src"))
         .withColumn("r", F.row_number().over(Window.partitionBy("split_group").orderBy(F.desc("n_src"), "source")))
         .where("r = 1").select("split_group", F.col("source").alias("main_source")))
    stats = (usable.groupBy("split_group").agg(F.count("*").alias("n"), F.sum("rop_binary").alias("p"),
                                                F.max("has_external").alias("has_external")).join(g, "split_group"))
    rows = [{"group_id": r["split_group"], "source": r["main_source"], "n": r["n"], "p": int(r["p"]),
             "has_external": r["has_external"]} for r in stats.collect()]
    split = assign(rows, external, seed)
    sdf = spark.createDataFrame(list(split.items()), "split_group string, split string")
    manifest = (usable.join(sdf, "split_group")
                .select(F.col("_id").alias("image_id"), "split", "source", "split_group", "patient_key", "rop_binary",
                        "rop_stage", "device", "eye", "silver_uri", "preprocess_version")
                .withColumn("split_version", F.lit(SPLIT_VERSION)).withColumn("split_seed", F.lit(seed))
                .withColumn("external_source", F.lit(external)))
    excluded = img.where("exclude_reason IS NOT NULL").select(F.col("_id").alias("image_id"), "source", "split_group", "exclude_reason")
    return manifest, excluded


def main():
    spark = SparkSession.builder.appName("j6-split").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    manifest, excluded = build(spark)
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG}.gold")
    (manifest.writeTo(f"{CATALOG}.gold.manifest").partitionedBy(F.col("split"))
     .tableProperty("rop.split_version", SPLIT_VERSION).tableProperty("rop.split_fractions", str(FRACTIONS))
     .createOrReplace())
    excluded.writeTo(f"{CATALOG}.gold.split_excluded").createOrReplace()
    m = spark.table(f"{CATALOG}.gold.manifest")
    m.groupBy("split").agg(F.count("*").alias("n"), F.countDistinct("split_group").alias("groups"),
                           F.round(F.avg("rop_binary"), 3).alias("pos_rate")).orderBy("split").show()
    m.groupBy("source").pivot("split").count().orderBy("source").show()
    spark.table(f"{CATALOG}.gold.split_excluded").groupBy("exclude_reason").count().orderBy(F.desc("count")).show(truncate=False)
    leak = m.groupBy("split_group").agg(F.countDistinct("split").alias("k")).where("k > 1").count()
    pleak = m.where("patient_key IS NOT NULL").groupBy("patient_key").agg(F.countDistinct("split").alias("k")).where("k > 1").count()
    print(f"{SPLIT_VERSION}: nhóm nằm ở > 1 split: {leak}; bệnh nhân nằm ở > 1 split: {pleak}")
    spark.stop()


if __name__ == "__main__":
    main()
