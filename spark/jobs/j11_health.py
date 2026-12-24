"""J11_health: chỉ số thẻ sức khỏe cho từng bộ dữ liệu (đề tài §6.15.2).

Đọc local.bronze.raw_files, local.silver.images_repaired, local.dq.repairs (lần chạy mới nhất),
work/stats/r/patients.parquet và ref/published_counts.csv. Ghi bảng dài
work/stats/health/health.parquet + .csv: source, group, metric, value, published, note
và work/stats/health/grades.csv (mức của từng nhóm). Cần chạy trước bronze_local, repair/run, export_stats.

    spark-submit spark/jobs/j11_health.py [--sims 100] [--seed 20261222]
"""
import argparse
import os

import numpy as np
import pandas as pd
from pyspark.sql import functions as F

from spark.common.mongo import session

OUT = "work/stats/health"
SMALL_GROUP = 5          # nhãn có ít hơn 5 bệnh nhân là nhóm quá nhỏ
SPLIT = (0.8, 0.1, 0.1)  # chia theo ảnh như các bài báo gốc
RULE_GROUP = {
    "R01_label_conflict_exact_dup": ("trung_lap", "trùng tuyệt đối khác nhãn (tệp)"),
    "R02_cross_source_dup": ("trung_lap", "trùng với bộ khác (tệp)"),
    "R03_toxoplasma_dg13": ("nhan", "bệnh khác ROP, giữ ngoài các tập (tệp)"),
    "R05_metadata_out_of_range": ("metadata", "giá trị ngoài khoảng hợp lý (tệp)"),
    "R06_sex_mismatch": ("metadata", "tên tệp mâu thuẫn bảng (tệp)"),
    "R11_possible_twins": ("metadata", "nghi sinh đôi dùng chung ảnh/nhóm (tệp)"),
    "R12_no_patient_id": ("metadata", "không có ID bệnh nhân (tệp)"),
    "R08_caption_overlay": ("dinh_danh", "chữ in đè (tệp)"),
    "R09_exif_identifiers": ("dinh_danh", "EXIF chứa ngày khám/serial (tệp)"),
}


def latest_repairs(spark):
    r = spark.table("local.dq.repairs")
    run = r.groupBy("run_id").agg(F.max("changed_at").alias("t")).orderBy(F.desc("t")).first()["run_id"]
    return (r.where(F.col("run_id") == run)
            .withColumn("source", F.split("record_id", ":").getItem(0))
            .groupBy("source", "rule_id").agg(F.countDistinct("record_id").alias("n")).toPandas(), run)


def leak_sim(img, sims, seed):
    """img: DataFrame pandas các ảnh dùng được của một nguồn, cột group_key. Trả về mảng tỉ lệ rò rỉ."""
    rng = np.random.default_rng(seed)
    keys = img["group_key"].to_numpy()
    n = len(keys)
    n_tr, n_va = int(round(n * SPLIT[0])), int(round(n * SPLIT[1]))
    out = []
    for _ in range(sims):
        p = rng.permutation(n)
        train, test = set(keys[p[:n_tr]]), keys[p[n_tr + n_va:]]
        out.append(np.mean([k in train for k in test]) if len(test) else np.nan)
    return np.array(out)


def main(sims, seed):
    spark = session("j11-health")
    spark.sparkContext.setLogLevel("ERROR")
    raw = spark.table("local.bronze.raw_files").where(~F.col("is_mask"))
    silver = spark.table("local.silver.images_repaired").where(~F.col("is_mask"))
    rep, run_id = latest_repairs(spark)
    pats = pd.read_parquet("work/stats/r/patients.parquet")
    pub = pd.read_csv("ref/published_counts.csv", dtype={"value": "float64"})
    rows = []

    def put(src, group, metric, value, published=None, note=None):
        rows.append({"source": src, "group": group, "metric": metric,
                     "value": None if value is None else float(value),
                     "published": None if published is None or pd.isna(published) else float(published),
                     "note": note})

    def pubv(src, metric):
        m = pub[(pub.source == src) & (pub.metric == metric)]
        return (m.value.iloc[0], m.note.iloc[0] if isinstance(m.note.iloc[0], str) else None) if len(m) else (None, None)

    scale = (raw.groupBy("source").agg(F.count("*").alias("files"), F.countDistinct("sha256").alias("distinct"),
                                       F.countDistinct("patient_raw").alias("patients")).toPandas())
    usable = (silver.where(F.col("status") == "ingested").groupBy("source")
              .agg(F.countDistinct("sha256").alias("usable")).toPandas())
    cross_pat = (raw.where(F.col("patient_raw").isNotNull()).groupBy("source", "sha256")
                 .agg(F.countDistinct("patient_raw").alias("p")).where("p > 1")
                 .groupBy("source").count().toPandas())
    lab = (silver.groupBy("source", "label_raw")
           .agg(F.countDistinct("patient_raw").alias("patients"), F.count("*").alias("files")).toPandas())
    # chất lượng tính trên ảnh dùng được sau sửa: images.parquet giữ trạng thái trước sửa của MongoDB nên bỏ
    # các ảnh silver đã cách ly. Không nối theo ảnh dùng được vì ảnh có chữ in đè được thay bằng bản không chữ
    # khi nạp (SHA256 trong MongoDB khác SHA256 tệp gốc)
    bad = silver.where(F.col("status") != "ingested").select(F.col("sha256").alias("image_id")).distinct()
    qual = (spark.read.parquet("work/stats/r/images.parquet").where(F.col("status") == "ingested")
            .join(bad, "image_id", "left_anti")
            .groupBy("source", F.coalesce("device", F.lit("(không rõ)")).alias("device"))
            .agg(F.count("*").alias("n"), F.expr("percentile(blur, 0.5)").alias("blur_med"),
                 F.expr("percentile(brightness, 0.5)").alias("bright_med")).toPandas())
    leak_in = (silver.where(F.col("status") == "ingested").select("source", "sha256", "group_key")
               .dropDuplicates(["source", "sha256"]).toPandas())

    for s in sorted(scale.source):
        sc = scale[scale.source == s].iloc[0]
        p_img, n_img = pubv(s, "images")
        p_pat, n_pat = pubv(s, "patients")
        put(s, "quy_mo", "tệp tải về", sc.files, p_img, n_img or ("chưa có số công bố" if p_img is None else None))
        put(s, "quy_mo", "ảnh khác nhau (SHA256)", sc.distinct)
        put(s, "quy_mo", "ảnh dùng được sau sửa", usable.set_index("source").usable.get(s, 0))
        put(s, "quy_mo", "bệnh nhân (ID trong tệp)", sc.patients if s != "hvdropdb" else None, p_pat,
            n_pat if s != "hvdropdb" else "tệp phát hành không có ID bệnh nhân")
        for m in ("images_table1", "patients_female", "patients_male"):
            v, n = pubv(s, m)
            if v is not None:
                put(s, "quy_mo", f"công bố: {m}", None, v, n)

        put(s, "trung_lap", "trùng tuyệt đối trong bộ (tệp thừa)", sc.files - sc.distinct)
        put(s, "trung_lap", "ảnh trùng gắn với nhiều ID bệnh nhân",
            cross_pat.set_index("source")["count"].get(s, 0))
        for rule, (g, label) in RULE_GROUP.items():
            v = rep[(rep.source == s) & (rep.rule_id == rule)].n
            put(s, g, label, int(v.iloc[0]) if len(v) else 0)

        ls = lab[lab.source == s]
        put(s, "nhan", "số mã nhãn gốc", len(ls))
        if ls.patients.sum():
            small = ls[ls.patients < SMALL_GROUP]
            put(s, "nhan", f"nhãn có < {SMALL_GROUP} bệnh nhân", len(small),
                note=", ".join(f"{r.label_raw}: {r.patients} BN/{r.files} tệp" for r in small.itertuples()) or None)
        else:
            put(s, "nhan", f"nhãn có < {SMALL_GROUP} bệnh nhân", None, note="không có ID bệnh nhân, không xét được")

        ps = pats[pats.source == s]
        for col, name in (("sex", "giới tính"), ("ga_weeks", "tuổi thai"), ("birth_weight_g", "cân nặng")):
            put(s, "metadata", f"thiếu {name} (bệnh nhân)", int(ps[col].isna().sum()) if len(ps) else None,
                note=None if len(ps) else "không có bảng bệnh nhân")
        v, _ = pubv(s, "ga_mean_weeks")
        put(s, "metadata", "tuổi thai trung bình (tuần)", round(ps.ga_weeks.mean(), 2) if len(ps) else None, v)
        v, _ = pubv(s, "bw_mean_g")
        put(s, "metadata", "cân nặng trung bình (g)", round(ps.birth_weight_g.mean(), 0) if len(ps) else None, v)

        for r in qual[qual.source == s].itertuples():
            put(s, "chat_luong", f"{r.device}: số ảnh", r.n)
            put(s, "chat_luong", f"{r.device}: trung vị độ nét", round(r.blur_med, 2))
            put(s, "chat_luong", f"{r.device}: trung vị độ sáng", round(r.bright_med, 2))

        li = leak_in[leak_in.source == s]
        lk = leak_sim(li, sims, seed)
        put(s, "ro_ri", f"ảnh test có nhóm trong train, trung vị {sims} lần chia theo ảnh", np.nanmedian(lk))
        put(s, "ro_ri", "khoảng 95% các lần chia: dưới", np.nanpercentile(lk, 2.5))
        put(s, "ro_ri", "khoảng 95% các lần chia: trên", np.nanpercentile(lk, 97.5))
        put(s, "ro_ri", "số nhóm (bệnh nhân hoặc nhóm trùng)", li.group_key.nunique(),
            note=("HVDROPDB: không có ID bệnh nhân, nhóm = ảnh trùng tuyệt đối; ảnh gần trùng và ảnh cùng bệnh "
                  "nhân không đếm được nên 0% là cận dưới") if s == "hvdropdb" else None)
        # điền sau khi chạy E11, E15
        for m in ("AUC chia theo ảnh", "AUC nguồn ngoài", "chênh lệch AUC"):
            put(s, "ro_ri", m, None, note="điền sau khi chạy E11")

    df = pd.DataFrame(rows)
    df["repair_run_id"] = run_id
    os.makedirs(OUT, exist_ok=True)
    df.to_parquet(f"{OUT}/health.parquet", index=False)
    df.to_csv(f"{OUT}/health.csv", index=False, encoding="utf-8")
    grades = grade(df)
    grades.to_csv(f"{OUT}/grades.csv", index=False, encoding="utf-8")
    print(grades.pivot(index="source", columns="group", values="grade").to_string())
    print(df[df.group == "ro_ri"].dropna(subset=["value"]).pivot(index="source", columns="metric", values="value")
          .round(3).to_string())
    spark.stop()


def pct(x):
    return f"{100 * x:.1f}".replace(".", ",") + "%"


def grade(df):
    """Mỗi nhóm một mức theo luật đơn giản, ghi kèm lý do (không gộp thành một điểm)."""
    out = []
    for s, d in df.groupby("source"):
        v = lambda g, m: d[(d.group == g) & d.metric.str.startswith(m)].value.fillna(0).sum()
        q = d[(d.group == "quy_mo") & (d.metric == "tệp tải về")].iloc[0]
        # số công bố tự mâu thuẫn (ví dụ bảng khác tóm tắt) cũng là điểm cần lưu ý
        clash = [n for n in d[(d.group == "quy_mo") & d.published.notna()].note if isinstance(n, str) and n]
        if pd.isna(q.published):
            g_scale, why = "chưa đối chiếu", "chưa có số công bố"
        elif q.value != q.published or clash:
            g_scale, why = "cần lưu ý", "; ".join([f"tệp {q.value:.0f} vs công bố {q.published:.0f}"] + clash)
        else:
            g_scale, why = "tốt", "khớp số công bố"
        out.append((s, "quy_mo", g_scale, why))
        conflict, dup = v("trung_lap", "trùng tuyệt đối khác nhãn"), v("trung_lap", "trùng tuyệt đối trong bộ")
        out.append((s, "trung_lap", "nghiêm trọng" if conflict else "cần lưu ý" if dup or v("trung_lap", "trùng với") else "tốt",
                    f"{conflict:.0f} tệp trùng khác nhãn, {dup:.0f} tệp thừa"))
        held, small = v("nhan", RULE_GROUP["R03_toxoplasma_dg13"][1]), v("nhan", "nhãn có <")
        small_na = d[(d.group == "nhan") & d.metric.str.startswith("nhãn có <")].value.isna().all()
        if small_na:
            out.append((s, "nhan", "chưa đánh giá được", "không có ID bệnh nhân để xét nhóm quá nhỏ"))
        else:
            out.append((s, "nhan", "cần lưu ý" if held or small else "tốt",
                        (f"{held:.0f} tệp mang mã bệnh khác ROP mà thẻ dữ liệu không ghi nghĩa, " if held else "")
                        + f"{small:.0f} nhãn quá nhỏ"))
        noid = v("metadata", "không có ID")
        bad = v("metadata", "giá trị ngoài") + v("metadata", "tên tệp mâu thuẫn") + v("metadata", "nghi sinh đôi")
        out.append((s, "metadata", "nghiêm trọng" if noid else "cần lưu ý" if bad else "tốt",
                    f"{noid:.0f} tệp không ID, {bad:.0f} tệp có cờ"))
        ident = v("dinh_danh", "")
        out.append((s, "dinh_danh", "cần lưu ý" if ident else "tốt", f"{ident:.0f} tệp (đã xóa/thay khi nạp)"))
        leak = d[(d.group == "ro_ri") & d.metric.str.startswith("ảnh test")].value.iloc[0]
        noid_leak = d[(d.group == "ro_ri") & d.note.fillna("").str.contains("cận dưới")]
        if len(noid_leak):
            out.append((s, "ro_ri", "chưa đánh giá được", f"{pct(leak)} là cận dưới (không có ID bệnh nhân)"))
        else:
            out.append((s, "ro_ri", "nghiêm trọng" if leak > 0.2 else "cần lưu ý" if leak > 0.05 else "tốt",
                        f"{pct(leak)} ảnh test rò rỉ khi chia theo ảnh"))
    return pd.DataFrame(out, columns=["source", "group", "grade", "why"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20261222)
    a = ap.parse_args()
    main(a.sims, a.seed)
