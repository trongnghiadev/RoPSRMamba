"""Xuất bảng nhỏ cho báo cáo R (đề tài §6.13): Spark tổng hợp, R chỉ đọc Parquet, không nối MongoDB.

    spark-submit spark/jobs/export_stats.py      -> work/stats/r/{patients,images,label_shift,pairs,visits}.parquet

- patients: một dòng/bệnh nhân (giới, tuổi thai, cân nặng, số lượt khám, thiết bị, có ROP hay không).
  `rop_any` lấy từ nhãn thống nhất của ảnh còn dùng được; null khi nguồn không có nhãn ROP (FARFUM chỉ có nhãn plus).
- images: một dòng/ảnh (độ nét, độ sáng, thiết bị, bệnh nhân, trạng thái, nhãn). Độ nét và độ sáng lấy từ
  J3 (`local.silver.image_qc`, đo trên ảnh thật sự được nạp) khi bảng có sẵn; không có thì dùng `qc` trong
  MongoDB (số đo lúc khảo sát; Ostrava đo trên bản có chữ in đè). Cột `qc_source` ghi nguồn đã dùng.
- visits: một dòng/lượt khám Ostrava cho A8 (tuổi thai, PMA, nhãn gộp từ ảnh còn dùng được). Chỉ Ostrava, vì PMA của các nguồn
  khác là giả lập. `rop` null khi không ảnh nào có nhãn ROP; `past_rop` lấy từ
  nhãn gốc DG9 "st.p. ROP": từng có ROP, nguồn không ghi đã điều trị hay tự thoái triển nên không có trong nhãn thống nhất.
- label_shift: số ảnh theo nguồn × nhãn trước và sau sửa dữ liệu (từ local.silver.images_repaired).
- pairs: 22 cặp trùng Shenzhen ↔ ROP-VL với nhãn hai bên đưa về cùng thang (giai đoạn).
Cần chạy trước: spark/jobs/bronze_local.py và spark/repair/run.py; nên chạy J1 và J3 để có số đo QC mới.
"""
import os

from pyspark.sql import functions as F

from spark.common.mongo import CASES, IMAGES, read, session

OUT = "work/stats/r"
CATALOG = os.environ.get("ROP_CATALOG", "local")


def stage(c):
    """Nhãn gốc Shenzhen/ROP-VL → thang chung: normal, stage1..5, arop, treated."""
    s = F.regexp_replace(F.lower(c), "[^a-z0-9]", "")
    return (F.when(s.contains("laser"), "treated").when(s == "arop", "arop")
            .when(s.startswith("normal"), "normal").otherwise(F.regexp_replace(s, "rop$", "")))


def visit_labels(img):
    """Nhãn gộp theo lượt khám. `past_rop`: có ảnh mang nhãn gốc DG9 của Ostrava."""
    return (img.where("status = 'ingested'").groupBy(F.col("case_id").alias("_id"))
            .agg(F.max("labels.unified.rop_binary").alias("rop"), F.max(F.get_json_object("labels.raw", "$.DG") == "9").alias("past_rop")))


def with_j3_qc(spark, images, table=None):
    """Thay độ nét, độ sáng bằng số đo J3 nếu có bảng; mọi ảnh phải có số đo J3, thiếu là lỗi."""
    table = table or f"{CATALOG}.silver.image_qc"
    if not spark.catalog.tableExists(table):
        print("QC: dùng qc trong MongoDB (chưa có", table + ")")
        return images.withColumn("qc_source", F.lit("mongo"))
    q = spark.table(table).select(F.col("_id").alias("image_id"), F.col("blur_lapvar").alias("blur_j3"),
                                  F.col("brightness").alias("brightness_j3"), "qc_version")
    j = images.join(q, "image_id", "left")
    missing = j.where("qc_version IS NULL").count()
    if missing:
        raise SystemExit(f"{missing} ảnh chưa có số đo J3: chạy lại J1 rồi J3")
    print("QC: dùng", table, "(", j.select("qc_version").distinct().first()[0], ")")
    return (j.withColumn("blur", F.col("blur_j3")).withColumn("brightness", F.col("brightness_j3"))
             .withColumn("qc_source", F.col("qc_version")).drop("blur_j3", "brightness_j3", "qc_version"))


def main():
    spark = session("export-stats")
    spark.sparkContext.setLogLevel("ERROR")
    os.makedirs(OUT, exist_ok=True)
    img = read(spark, "images", schema=IMAGES)
    cases = read(spark, "cases", schema=CASES)

    images = img.select(F.col("_id").alias("image_id"), "source", "device", "patient_key", "status",
                        F.col("qc.blur_lapvar").alias("blur"), F.col("qc.brightness").alias("brightness"),
                        F.col("labels.unified.rop_binary").alias("rop_binary"), "width", "height")
    images = with_j3_qc(spark, images)
    images.toPandas().to_parquet(f"{OUT}/images.parquet", index=False)

    rop = (images.where("status = 'ingested' AND patient_key IS NOT NULL").groupBy("patient_key")
           .agg(F.max("rop_binary").alias("rop_any"), F.count("*").alias("n_images")))
    pts = (cases.where("patient_key IS NOT NULL").groupBy("source", "patient_key")
           .agg(F.first("sex", ignorenulls=True).alias("sex"), F.first("ga_weeks", ignorenulls=True).alias("ga_weeks"),
                F.first("birth_weight_g", ignorenulls=True).alias("birth_weight_g"), F.count("*").alias("n_exams"),
                F.concat_ws(";", F.sort_array(F.collect_set("device"))).alias("devices"))
           .join(rop, "patient_key", "left"))
    pts.toPandas().to_parquet(f"{OUT}/patients.parquet", index=False)

    lab = visit_labels(img)
    visits = (cases.where("source = 'ostrava'").select("_id", "patient_key", "ga_weeks", "pma_weeks", "exam_date", "case_code")
              .join(lab, "_id", "left").drop("_id"))
    visits.toPandas().to_parquet(f"{OUT}/visits.parquet", index=False)

    s = spark.table("local.silver.images_repaired").where(~F.col("is_mask"))
    first = s.groupBy("source", "sha256").agg(F.first("label_raw").alias("label_raw"),
                                              F.max(F.col("status") == "ingested").alias("kept"))
    shift = (first.groupBy("source", "label_raw")
             .agg(F.count("*").alias("before"), F.sum(F.col("kept").cast("int")).alias("after")))
    shift.toPandas().to_parquet(f"{OUT}/label_shift.parquet", index=False)

    b = spark.table("local.bronze.raw_files")
    p = (spark.table("local.bronze.cross_source_pairs")
         .join(b.where("source = 'rop_vl'").select(F.col("source_path").alias("ropvl"), F.col("label_raw").alias("label_ropvl")), "ropvl")
         .join(b.where("source = 'shenzhen'").select(F.col("source_path").alias("shz"), F.col("label_raw").alias("label_shz")), "shz")
         .withColumn("stage_ropvl", stage(F.col("label_ropvl"))).withColumn("stage_shz", stage(F.col("label_shz"))))
    p.toPandas().to_parquet(f"{OUT}/pairs.parquet", index=False)
    for n in ("images", "patients", "label_shift", "pairs", "visits"):
        print(n, len(__import__("pandas").read_parquet(f"{OUT}/{n}.parquet")), "dòng")
    spark.stop()


if __name__ == "__main__":
    main()
