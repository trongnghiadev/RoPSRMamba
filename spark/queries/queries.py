"""Bộ truy vấn chuẩn Q1–Q10 trên MongoDB (đề tài §6.11). Mỗi hàm trả về một DataFrame."""
from pyspark.ml.feature import Bucketizer
from pyspark.sql import Window
from pyspark.sql import functions as F

from spark.common import mongo


def images(spark, ingested_only=False):
    pipe = [{"$match": {"status": "ingested"}}] if ingested_only else None
    return mongo.read(spark, "images", pipe, mongo.IMAGES)


def q01_counts(spark):
    """Số tệp, ảnh, ca, bệnh nhân theo nguồn và trạng thái.

    Ca và bệnh nhân đếm cả các bản trùng đã gộp vào `also_seen_at`: nếu chỉ đếm theo
    `images.patient_key`, bệnh nhân có toàn bộ ảnh trùng với ảnh của người khác sẽ biến mất
    (gặp thật ở Shenzhen: bệnh nhân 8758).
    """
    img = images(spark)
    cases = mongo.read(spark, "cases", [{"$project": {"patient_key": 1}}], mongo.CASES)
    by_status = (img.groupBy("source", "status")
                 .agg(F.count("*").alias("images"), F.countDistinct("case_id").alias("cases"),
                      F.countDistinct("patient_key").alias("patients")))
    own = img.select("source", "case_id")
    merged = (img.select(F.explode("also_seen_at").alias("a"))
              .select(F.col("a.source").alias("source"), F.col("a.case_id").alias("case_id")))
    case_keys = (own.unionByName(merged).distinct()
                 .join(cases.select(F.col("_id").alias("case_id"), "patient_key"), "case_id", "left")
                 .groupBy("source").agg(F.countDistinct("case_id").alias("cases"),
                                        F.countDistinct("patient_key").alias("patients")))
    total = (img.groupBy("source")
             .agg(F.count("*").alias("images"),
                  # mỗi ảnh = 1 tệp + các bản trùng tuyệt đối đã gộp (also_seen_at)
                  F.sum(1 + F.size("also_seen_at")).alias("files"))
             .join(case_keys, "source", "left")
             .withColumn("status", F.lit("all")))
    return by_status.unionByName(total, allowMissingColumns=True).orderBy("source", "status")


def q02_label_distribution(spark):
    """Phân bố nhãn thống nhất theo nguồn × thiết bị (cube: có cả dòng tổng theo từng chiều)."""
    img = images(spark, ingested_only=True)
    u = "labels.unified"
    return (img.select("source", F.coalesce("device", F.lit("(không rõ)")).alias("device"),
                       F.col(f"{u}.rop_binary").alias("rop_binary"), F.col(f"{u}.rop_stage").alias("rop_stage"),
                       F.col(f"{u}.plus_status").alias("plus_status"), F.col(f"{u}.treated").alias("treated"))
            .cube("source", "device", "rop_binary")
            .agg(F.count("*").alias("images"),
                 F.sum(F.col("treated").cast("int")).alias("treated"),
                 F.sum((F.col("plus_status") == "plus").cast("int")).alias("plus"))
            .orderBy(F.col("source").asc_nulls_last(), F.col("device").asc_nulls_last(),
                     F.col("rop_binary").asc_nulls_last()))


def q03_rop_by_ga_bw(spark):
    """Ca có ROP theo nhóm tuổi thai và cân nặng lúc sinh (ROP của ca suy từ nhãn ảnh)."""
    img = images(spark, ingested_only=True)
    case_rop = (img.groupBy("case_id")
                .agg(F.max("labels.unified.rop_binary").alias("rop")))
    cases = mongo.read(spark, "cases", [{"$project": {"ga_weeks": 1, "birth_weight_g": 1, "source": 1}}], mongo.CASES)
    df = (cases.join(case_rop, cases["_id"] == case_rop["case_id"])
          .where(F.col("rop").isNotNull() & F.col("ga_weeks").isNotNull() & F.col("birth_weight_g").isNotNull()))
    df = Bucketizer(splits=[0, 28, 32, 37, float("inf")], inputCol="ga_weeks", outputCol="ga_b").transform(df)
    df = Bucketizer(splits=[0, 1000, 1500, 2500, float("inf")], inputCol="birth_weight_g", outputCol="bw_b").transform(df)
    ga = F.element_at(F.array(*[F.lit(x) for x in ["<28", "28-31", "32-36", ">=37"]]), F.col("ga_b").cast("int") + 1)
    bw = F.element_at(F.array(*[F.lit(x) for x in ["<1000", "1000-1499", "1500-2499", ">=2500"]]), F.col("bw_b").cast("int") + 1)
    return (df.groupBy(ga.alias("ga_group"), bw.alias("bw_group"))
            .agg(F.count("*").alias("cases"), F.sum("rop").alias("rop_cases"))
            .withColumn("rop_rate", F.round(F.col("rop_cases") / F.col("cases"), 3))
            .orderBy("ga_group", "bw_group"))


def q04_duplicates(spark):
    """Nhóm trùng có ảnh từ nhiều nguồn hoặc nhiều bệnh nhân; cặp mâu thuẫn nhãn."""
    img = images(spark)
    u = "labels.unified"
    groups = (img.where(F.col("dup_group").isNotNull())
              .groupBy("dup_group")
              .agg(F.count("*").alias("images"),
                   F.sort_array(F.collect_set("source")).alias("sources"),
                   F.countDistinct("patient_key").alias("patients"),
                   # chỉ so ảnh có nhãn (như write_back.py): ảnh phân đoạn HVDROPDB không nhãn không phải mâu thuẫn
                   F.collect_set(F.when(F.col(f"{u}.rop_binary").isNotNull(),
                                        F.to_json(F.struct(F.col(f"{u}.rop_binary"), F.col(f"{u}.rop_stage"),
                                                           F.col(f"{u}.treated"), F.col(f"{u}.aggressive_rop"))))).alias("labels"))
              .withColumn("n_sources", F.size("sources"))
              .withColumn("label_conflict", F.size("labels") > 1))
    multi = groups.where((F.col("n_sources") > 1) | (F.col("patients") > 1))
    exact_conflict = (img.where(F.col("exclude_reason") == "label_conflict_exact_duplicate")
                      .groupBy("source").count())
    return multi, exact_conflict


def q05_quality(spark):
    """Chất lượng ảnh theo thiết bị và độ phân giải; tỉ lệ ảnh có cờ QC."""
    img = images(spark, ingested_only=True)
    return (img.withColumn("device", F.coalesce("device", F.lit("(không rõ)")))
            .withColumn("resolution", F.concat_ws("x", "width", "height"))
            .groupBy("source", "device", "resolution")
            .agg(F.count("*").alias("images"),
                 F.percentile_approx("qc.brightness", [0.25, 0.5, 0.75]).alias("brightness_q"),
                 F.percentile_approx("qc.blur_lapvar", [0.25, 0.5, 0.75]).alias("sharpness_q"),
                 F.round(F.avg((F.size("qc.flags") > 0).cast("int")), 3).alias("flag_rate"))
            .orderBy("source", F.desc("images")))


def q06_patient_followup(spark):
    """Thay đổi giai đoạn giữa hai lượt khám liên tiếp của cùng bệnh nhân."""
    img = images(spark, ingested_only=True)
    stage = (img.groupBy("case_id").agg(F.max("labels.unified.rop_stage").alias("stage"),
                                         F.max("labels.unified.rop_binary").alias("rop")))
    cases = mongo.read(spark, "cases", [{"$project": {"patient_key": 1, "exam_date": 1, "source": 1, "pma_weeks": 1}}],
                       mongo.CASES)
    w = Window.partitionBy("patient_key").orderBy("exam_date")
    df = (cases.join(stage, cases["_id"] == stage["case_id"], "left")
          .withColumn("visit", F.row_number().over(w))
          .withColumn("prev_stage", F.lag("stage").over(w))
          .withColumn("days_since_prev", F.datediff("exam_date", F.lag("exam_date").over(w))))
    per_patient = (df.groupBy("source", "patient_key")
                   .agg(F.max("visit").alias("visits"),
                        F.sum((F.col("stage") > F.col("prev_stage")).cast("int")).alias("progressions"),
                        F.sum((F.col("stage") < F.col("prev_stage")).cast("int")).alias("regressions")))
    return (per_patient.groupBy("source")
            .agg(F.count("*").alias("patients"), F.sum("visits").alias("cases"),
                 F.sum((F.col("visits") > 1).cast("int")).alias("patients_multi_visit"),
                 F.sum("progressions").alias("stage_progressions"), F.sum("regressions").alias("stage_regressions"))
            .orderBy("source"))


def q07_confusion(spark):
    """Ma trận nhầm lẫn và độ tin cậy của dự đoán theo nguồn, thiết bị (dự đoán giả lập)."""
    img = images(spark, ingested_only=True).select(F.col("_id").alias("image_id"), "source", "device",
                                                    F.col("labels.unified.rop_binary").alias("truth"))
    pred = mongo.read(spark, "predictions", [{"$match": {"model_version": "rop-ensemble:0.1.0-sim"}}], mongo.PREDICTIONS)
    df = pred.join(img, "image_id").where(F.col("truth").isNotNull())
    p = (F.col("pred") == "rop").cast("int")
    return (df.groupBy("source", F.coalesce("device", F.lit("(không rõ)")).alias("device"))
            .agg(F.sum(((p == 1) & (F.col("truth") == 1)).cast("int")).alias("tp"),
                 F.sum(((p == 1) & (F.col("truth") == 0)).cast("int")).alias("fp"),
                 F.sum(((p == 0) & (F.col("truth") == 0)).cast("int")).alias("tn"),
                 F.sum(((p == 0) & (F.col("truth") == 1)).cast("int")).alias("fn"),
                 F.round(F.avg("confidence"), 3).alias("mean_confidence"))
            .withColumn("sensitivity", F.round(F.col("tp") / (F.col("tp") + F.col("fn")), 3))
            .withColumn("specificity", F.round(F.col("tn") / (F.col("tn") + F.col("fp")), 3))
            .orderBy("source", "device"))


def q08_drift(spark):
    """Dự đoán ngoài phân bố và drift theo thiết bị và theo tuần."""
    img = images(spark).select(F.col("_id").alias("image_id"), "device")
    pred = mongo.read(spark, "predictions", None, mongo.PREDICTIONS)
    return (pred.join(img, "image_id")
            .groupBy(F.coalesce("device", F.lit("(không rõ)")).alias("device"), F.window("created_at", "7 days").alias("w"))
            .agg(F.count("*").alias("predictions"), F.round(F.avg(F.col("ood_flag").cast("int")), 4).alias("ood_rate"),
                 F.round(F.avg("drift_score"), 4).alias("mean_drift"))
            .select("device", F.col("w.start").alias("week_start"), "predictions", "ood_rate", "mean_drift")
            .orderBy("device", "week_start"))


def has_bit(col, bit):
    return F.col(col).bitwiseAND(F.lit(1 << bit).cast("long")) != 0


def q09_permissions(spark, bits=(6, 13)):
    """Ai có quyền X ở mỗi đơn vị; ai có quyền khác vai trò mặc định."""
    users = mongo.read(spark, "users", None, mongo.USERS)
    roles = mongo.read(spark, "roles", None, mongo.ROLES)
    holders = (users.select("_id", "org_id", "status", "effective_mask",
                            *[has_bit("effective_mask", b).alias(f"bit_{b}") for b in bits]))
    role_mask = (users.select("_id", F.explode("roles").alias("role"))
                 .join(roles.withColumnRenamed("_id", "role"), "role")
                 .groupBy("_id").agg(F.aggregate(F.collect_list("mask"), F.lit(0).cast("long"),
                                                 lambda a, m: a.bitwiseOR(m)).alias("role_mask")))
    differs = (users.join(role_mask, "_id")
               .where((F.col("grant_mask") != 0) | (F.col("deny_mask") != 0) | (F.col("effective_mask") != F.col("role_mask")))
               .select("_id", "org_id", "roles", F.format_string("0x%X", "role_mask").alias("role_mask"),
                       F.format_string("0x%X", "effective_mask").alias("effective_mask"), "status"))
    return holders, differs


def q10_activity(spark):
    """Job theo trạng thái, thời gian chạy p50/p95; người tạo ca nhiều nhất; số thay đổi quyền theo người thực hiện."""
    jobs = mongo.read(spark, "jobs", None, mongo.JOBS)
    dur = F.col("finished_at").cast("double") - F.col("created_at").cast("double")
    by_status = (jobs.groupBy("status")
                 .agg(F.count("*").alias("jobs"), F.percentile_approx(dur, 0.5).alias("p50_s"),
                      F.percentile_approx(dur, 0.95).alias("p95_s"), F.max("attempts").alias("max_attempts")))
    cases = mongo.read(spark, "cases", [{"$project": {"created_by": 1}}], mongo.CASES)
    audit = mongo.read(spark, "audit_logs", None, mongo.AUDIT)
    creators = (cases.groupBy(F.col("created_by").alias("user_id")).agg(F.count("*").alias("cases_created"))
                .join(audit.groupBy(F.col("actor_id").alias("user_id")).agg(F.count("*").alias("audit_actions")),
                      "user_id", "left")
                .orderBy(F.desc("cases_created")))
    return by_status, creators
