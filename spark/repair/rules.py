"""Cài đặt các quy tắc trong rules.yaml. Mỗi hàm nhận DataFrame làm việc `w` (một dòng/tệp) và trả về
(w mới, DataFrame thay đổi [record_id, field, before, after], số đối tượng bị ảnh hưởng theo đơn vị của quy tắc)."""
from pyspark.sql import Window
from pyspark.sql import functions as F

CH = ["record_id", "field", "before", "after"]


def _changes(df, field, before, after):
    return df.select("record_id", F.lit(field).alias("field"), F.col(before).cast("string").alias("before"),
                     F.col(after).cast("string").alias("after")) if isinstance(before, str) else \
        df.select("record_id", F.lit(field).alias("field"), before.cast("string").alias("before"), after.cast("string").alias("after"))


def _quarantine(w, cond, reason):
    hit = w.where(cond & (F.col("status") == "ingested"))
    ch = _changes(hit, "status", F.col("status"), F.lit("excluded"))
    w = (w.withColumn("_q", cond & (F.col("status") == "ingested"))
         .withColumn("status", F.when(F.col("_q"), F.lit("excluded")).otherwise(F.col("status")))
         .withColumn("exclude_reason", F.when(F.col("_q"), F.lit(reason)).otherwise(F.col("exclude_reason")))
         .withColumn("flags", F.when(F.col("_q"), F.array_union("flags", F.array(F.lit(reason)))).otherwise(F.col("flags")))
         .drop("_q"))
    return w, ch


def _flag(w, cond, flag):
    return w.withColumn("flags", F.when(cond, F.array_union("flags", F.array(F.lit(flag)))).otherwise(F.col("flags")))


def r01(w, ctx):
    img = w.where(~F.col("is_mask"))
    bad = (img.where(F.col("label_raw").isNotNull()).groupBy("source", "sha256")
           .agg(F.countDistinct("label_raw").alias("n")).where("n > 1").select("source", "sha256", F.lit(True).alias("_c")))
    w = w.join(bad, ["source", "sha256"], "left").withColumn("_c", F.coalesce("_c", F.lit(False)))
    w, ch = _quarantine(w, F.col("_c"), "label_conflict_exact_duplicate")
    return w.drop("_c"), ch, bad.count()


def _canon(c):
    s = F.regexp_replace(F.lower(c), "[^a-z0-9]", "")
    s = F.regexp_replace(s, "rop$", "")
    return F.when(s.contains("laser"), F.lit("treated")).otherwise(s)


def r02(w, ctx):
    pairs = ctx["spark"].table("local.bronze.cross_source_pairs")
    a = w.where("source = 'rop_vl'").select(F.col("source_path").alias("ropvl"), F.col("record_id").alias("rid_a"),
                                            F.col("sha256").alias("sha_a"), F.col("label_raw").alias("lab_a"))
    b = w.where("source = 'shenzhen'").select(F.col("source_path").alias("shz"), F.col("record_id").alias("rid_b"),
                                              F.col("label_raw").alias("lab_b"))
    p = (pairs.join(a, "ropvl").join(b, "shz")
         .withColumn("dg", F.concat(F.lit("xs_"), F.substring("sha_a", 1, 12)))
         .withColumn("differs", _canon(F.col("lab_a")) != _canon(F.col("lab_b"))))
    ctx["r02_label_differs_pairs"] = p.where("differs").count()
    m = (p.select(F.col("rid_a").alias("record_id"), "dg", "differs")
         .unionByName(p.select(F.col("rid_b").alias("record_id"), "dg", "differs"))
         .groupBy("record_id").agg(F.min("dg").alias("dg"), F.max("differs").alias("differs")))  # một ảnh có thể ở nhiều cặp
    w = w.join(m, "record_id", "left")
    ch = _changes(w.where(F.col("dg").isNotNull()), "dup_group", F.col("dup_group"), F.col("dg"))
    w = w.withColumn("dup_group", F.coalesce("dg", "dup_group"))
    w, ch2 = _quarantine(w, F.coalesce("differs", F.lit(False)), "label_conflict_near_duplicate")
    ctx["r02_quarantined"] = ch2.count()
    return w.drop("dg", "differs"), ch.unionByName(ch2), p.count()


def r03(w, ctx):
    cond = F.col("label_raw") == "DG13"
    n = w.where(cond).select("sha256").distinct().count()
    w, ch = _quarantine(w, cond, "undefined_label_code_DG13")
    return w, ch, n


def r04(w, ctx):
    cond = F.col("ext").isin("jpg", "jpeg") & (F.col("fmt") == "png")
    hit = w.where(cond)
    ch = _changes(hit, "format", F.lit("jpeg"), F.col("fmt"))
    w = _flag(w.withColumn("format", F.when(cond, F.col("fmt")).otherwise(F.col("format"))), cond, "extension_mismatch_png_as_jpg")
    return w, ch, hit.count()


def r05(w, ctx):
    far = (F.col("source") == "farfum") & ((F.col("bw") < 300) | (F.col("ga") < 22))
    shz = (F.col("source") == "shenzhen") & (F.col("bw").isNull() | (F.col("bw") <= 0))
    cond = far | shz
    hit = w.where(cond)
    ch = (_changes(hit.where(F.col("bw").isNotNull()), "birth_weight_g", F.col("bw"), F.lit(None))
          .unionByName(_changes(hit.where(far), "ga_weeks", F.col("ga"), F.lit(None))))
    n = hit.select("source", "patient_raw").distinct().count()
    w = (_flag(w, cond, "metadata_out_of_range")
         .withColumn("ga", F.when(far, F.lit(None)).otherwise(F.col("ga")))
         .withColumn("bw", F.when(cond, F.lit(None)).otherwise(F.col("bw"))))
    return w, ch, n


def r06(w, ctx):
    cond = (F.col("source") == "ostrava") & (F.col("sex_name") != F.col("sex_table"))
    hit = w.where(cond)
    ch = _changes(hit, "sex", F.col("sex_name"), F.col("sex_table"))
    n = hit.select("patient_raw", "series").distinct().count()
    w = _flag(w.withColumn("sex", F.when(cond, F.col("sex_table")).otherwise(F.col("sex"))), cond, "source_inconsistency")
    return w, ch, n


def r07(w, ctx):
    cond = (F.col("source") == "ostrava") & (F.col("pma_name") != F.col("pma_table"))
    hit = w.where(cond)
    ch = _changes(hit, "pma_weeks", F.col("pma_name"), F.col("pma_table"))
    n = hit.select("patient_raw", "series").distinct().count()
    return w.withColumn("pma", F.when(cond, F.col("pma_table")).otherwise(F.col("pma"))), ch, n


def r08(w, ctx):
    cond = (F.col("source") == "ostrava") & F.col("device_raw").isin("D2", "D3")
    hit = w.where(cond)
    ch = _changes(hit, "ingest_folder", F.lit("images"), F.lit("images_stack_without_captions"))
    w = w.withColumn("ingest_folder", F.when(cond, F.lit("images_stack_without_captions")).otherwise(F.col("ingest_folder")))
    return w, ch, hit.count()


def r09(w, ctx):
    cond = F.col("exif_n") > 0
    hit = w.where(cond)
    ch = _changes(hit, "exif_tags", F.col("exif_n"), F.lit(0))
    w = _flag(w.withColumn("exif_tags", F.when(cond, F.lit(0)).otherwise(F.col("exif_tags"))), cond, "exif_stripped")
    return w, ch, hit.count()


def r10(w, ctx):
    cond = F.col("is_mask") & (F.col("device_raw") == "Neo") & (F.col("mask_levels") > 2)
    hit = w.where(cond)
    ch = _changes(hit, "mask_threshold", F.lit(None), F.lit(127))
    return w.withColumn("mask_threshold", F.when(cond, F.lit(127)).otherwise(F.col("mask_threshold"))), ch, hit.count()


def r11(w, ctx):
    keys = {"ostrava": ["sex_table", "ga_table", "bw_table"], "farfum": ["dob_table", "bw_table", "ga_table"]}
    groups, pairs = [], 0
    for src, k in keys.items():
        pts = w.where((F.col("source") == src) & ~F.col("is_mask")).select("patient_raw", *k).distinct()
        cl = (pts.groupBy(*k).agg(F.sort_array(F.collect_set("patient_raw")).alias("pts"))
              .where(F.size("pts") > 1))
        n = sum(len(r["pts"]) * (len(r["pts"]) - 1) // 2 for r in cl.collect())
        ctx[f"r11_pairs_{src}"] = n
        pairs += n
        groups.append(cl.select(F.lit(src).alias("source"), F.explode("pts").alias("patient_raw"),
                                F.concat(F.lit(src + ":twin:"), F.array_join("pts", "+")).alias("tg")))
    g = groups[0].unionByName(groups[1]).groupBy("source", "patient_raw").agg(F.min("tg").alias("tg"))
    w = w.join(g, ["source", "patient_raw"], "left")
    ch = _changes(w.where(F.col("tg").isNotNull()), "group_key", F.col("group_key"), F.col("tg"))
    w = _flag(w.withColumn("group_key", F.coalesce("tg", "group_key")), F.col("tg").isNotNull(), "possible_twin")
    return w.drop("tg"), ch, pairs


def r12(w, ctx):
    cond = (F.col("source") == "hvdropdb") & ~F.col("is_mask")
    hit = w.where(cond)
    gk = F.concat(F.lit("hvdropdb:img:"), F.substring("sha256", 1, 16))
    ch = _changes(hit, "group_key", F.col("group_key"), gk)
    w = _flag(w.withColumn("group_key", F.when(cond, gk).otherwise(F.col("group_key"))), cond, "no_patient_id")
    return w, ch, hit.select("sha256").distinct().count()


RULES = {"R01_label_conflict_exact_dup": r01, "R02_cross_source_dup": r02, "R03_undefined_label_dg13": r03,
         "R04_png_named_jpg": r04, "R05_metadata_out_of_range": r05, "R06_sex_mismatch": r06, "R07_pma_from_table": r07,
         "R08_caption_overlay": r08, "R09_exif_identifiers": r09, "R10_neo_mask_not_binary": r10,
         "R11_possible_twins": r11, "R12_no_patient_id": r12}
