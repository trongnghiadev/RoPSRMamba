"""Data contracts (đề tài §6.6) trên `gold.manifest`, `contract_version` ct-0.1.

Mỗi hàm nhận DataFrame Spark và trả dict {check, passed, value, threshold, detail}; J7 chạy tất cả, ghi `dq.results`,
có mục không đạt thì dừng (không tạo `data_version`). Các hàm không đọc bảng theo tên, nên test truyền DataFrame tự dựng
để cố ý phá từng contract.
"""
from pyspark.sql import functions as F

CONTRACT_VERSION = "ct-0.1"
INTERNAL = ("train", "val", "test")
MAX_QC_POOR = 0.02            # tỉ lệ ảnh QC kém tối đa mỗi split
MAX_POS_DIFF = 0.05           # tỉ lệ dương mỗi split nội bộ lệch tối đa so với toàn bộ phần nội bộ
MAX_SIZE_DIFF = 0.03          # tỉ lệ số ảnh mỗi split nội bộ lệch tối đa so với tỉ lệ đích
# "QC kém" = ảnh có cờ lỗi ở J3/J5 hoặc không có dòng QC. Chưa dùng ngưỡng blur/brightness/fov_ratio: A3 cho thấy các
# chỉ số này phụ thuộc thiết bị, ngưỡng chung sẽ loại oan cả một thiết bị. Trên dữ liệu hiện tại C10 = 0 (J6 đã loại ảnh
# không có silver), nên contract này chủ yếu chặn trường hợp J3/J5 chạy lỗi hàng loạt.
QC_POOR_FLAGS = ("decode_failed", "file_missing", "fov_not_found")   # cờ J3/J5; `preprocess_failed:*` cũng tính


def result(check, passed, value, threshold, detail=""):
    return {"check": check, "passed": bool(passed), "value": float(value), "threshold": float(threshold), "detail": str(detail)}


def _leak(m, key, name):
    """Số giá trị `key` (khác null) nằm ở > 1 split."""
    bad = (m.where(F.col(key).isNotNull()).groupBy(key).agg(F.countDistinct("split").alias("k")).where("k > 1"))
    n = bad.count()
    ex = [r[key] for r in bad.limit(5).collect()]
    return result(name, n == 0, n, 0, f"ví dụ: {ex}" if n else "")


def unique_ids(m):
    n = m.count() - m.select("image_id").distinct().count()
    return result("C01_unique_image_id", n == 0, n, 0)


def no_group_leak(m):
    return _leak(m, "split_group", "C02_no_split_group_leak")


def no_patient_leak(m):
    return _leak(m, "patient_key", "C03_no_patient_leak")


def no_dup_group_leak(m, dedup):
    """dedup: (_id, dup_group) của J4."""
    j = m.join(dedup.select(F.col("_id").alias("image_id"), "dup_group"), "image_id", "left")
    return _leak(j, "dup_group", "C04_no_dup_group_leak")


def no_repair_key_leak(m, repaired):
    """repaired: (sha256, group_key, source, patient_raw) sau sửa dữ liệu: khóa bệnh nhân, cặp nghi sinh đôi, tệp có ở hai
    bệnh nhân. Ảnh nhận khóa theo cả sha256 lẫn `patient_key` (= `nguồn:mã`), vì bản có chữ in đè của Ostrava (R08) không
    khớp sha256 với bảng sửa; chỉ nối theo sha256 thì bỏ sót cặp sinh đôi của các ảnh đó."""
    by_sha = m.join(repaired.select(F.col("sha256").alias("image_id"), "group_key"), "image_id")
    by_pk = m.join(repaired.where("patient_raw IS NOT NULL")
                   .select(F.concat_ws(":", "source", "patient_raw").alias("patient_key"), "group_key"), "patient_key")
    keys = by_sha.select("image_id", "split", "group_key").union(by_pk.select("image_id", "split", "group_key")).distinct()
    return _leak(keys, "group_key", "C05_no_repair_key_leak")


def external_isolated(m):
    """test_external chỉ có nguồn test ngoài; không nhóm nào vừa ở test_external vừa ở split nội bộ."""
    ext = m.where("split = 'test_external'")
    wrong_src = ext.where(F.col("source") != F.col("external_source")).count()
    internal_ext = m.where("split <> 'test_external'").where(F.col("source") == F.col("external_source")).count()
    shared = m.where("split <> 'test_external'").join(ext.select("split_group").distinct(), "split_group").count()
    n = wrong_src + internal_ext + shared
    return result("C06_external_isolated", n == 0, n, 0,
                  f"nguồn lạ trong test ngoài {wrong_src}, nguồn ngoài trong split nội bộ {internal_ext}, nhóm dùng chung {shared}")


def all_labeled(m):
    n = m.where(~F.col("rop_binary").isin(0, 1) | F.col("rop_binary").isNull()).count()
    return result("C07_all_rop_binary", n == 0, n, 0)


def known_splits(m):
    n = m.where(~F.col("split").isin(*INTERNAL, "test_external") | F.col("split").isNull()).count()
    missing = [s for s in INTERNAL + ("test_external",) if m.where(F.col("split") == s).limit(1).count() == 0]
    return result("C08_known_splits", n == 0 and not missing, n + len(missing), 0, f"split thiếu: {missing}" if missing else "")


def single_versions(m):
    k = {c: m.select(c).distinct().count() for c in ("split_version", "preprocess_version", "external_source", "split_seed")}
    bad = {c: v for c, v in k.items() if v != 1}
    return result("C09_single_versions", not bad, len(bad), 0, str(bad) if bad else "")


def qc_poor_rate(m, qc, pre):
    """qc: (_id, flags) của J3; pre: (_id, flags) của J5. Tỉ lệ QC kém lớn nhất trong các split."""
    flags = (qc.select(F.col("_id").alias("image_id"), F.col("flags").alias("f3"))
             .join(pre.select(F.col("_id").alias("image_id"), F.col("flags").alias("f5")), "image_id", "full"))
    poor = F.exists(F.concat(F.coalesce("f3", F.array()), F.coalesce("f5", F.array())),
                    lambda f: f.isin(*QC_POOR_FLAGS) | f.startswith("preprocess_failed"))
    j = m.join(flags, "image_id", "left").withColumn("poor", poor | F.col("f3").isNull())   # không có QC = kém
    rates = {r["split"]: r["rate"] for r in j.groupBy("split").agg(F.avg(F.col("poor").cast("double")).alias("rate")).collect()}
    worst = max(rates.values()) if rates else 0.0
    return result("C10_qc_poor_rate", worst <= MAX_QC_POOR, worst, MAX_QC_POOR, {k: round(v, 4) for k, v in sorted(rates.items())})


def label_balance(m):
    i = m.where(F.col("split").isin(*INTERNAL))
    overall = i.agg(F.avg("rop_binary")).first()[0] or 0.0
    rates = {r["split"]: r["p"] for r in i.groupBy("split").agg(F.avg("rop_binary").alias("p")).collect()}
    worst = max((abs(p - overall) for p in rates.values()), default=0.0)
    return result("C11_label_balance", worst <= MAX_POS_DIFF, worst, MAX_POS_DIFF,
                  f"toàn bộ {overall:.3f}; " + ", ".join(f"{k} {v:.3f}" for k, v in sorted(rates.items())))


def split_sizes(m, fractions):
    i = m.where(F.col("split").isin(*INTERNAL))
    total = i.count()
    got = {r["split"]: r["count"] / total for r in i.groupBy("split").count().collect()} if total else {}
    worst = max((abs(got.get(s, 0.0) - f) for s, f in fractions.items()), default=1.0)
    return result("C12_split_sizes", worst <= MAX_SIZE_DIFF, worst, MAX_SIZE_DIFF,
                  ", ".join(f"{k} {v:.3f}" for k, v in sorted(got.items())))


def silver_files(m, exists_fn):
    """exists_fn(uri, sha) -> bool, chạy trên executor (mapInPandas): tệp silver tồn tại và đúng SHA256 ghi ở J5."""
    import pandas as pd

    def run(it):
        for pdf in it:
            yield pd.DataFrame({"bad": [int(not exists_fn(u, h)) for u, h in zip(pdf["silver_uri"], pdf["silver_sha256"])]})
    n = m.select("silver_uri", "silver_sha256").mapInPandas(run, "bad int").agg(F.sum("bad")).first()[0] or 0
    return result("C13_silver_files", n == 0, n, 0)


def shard_count(m, shards):
    """Sau J8: số mẫu trong shard của mỗi split = số dòng manifest của split đó. shards: (split, n)."""
    a = {r["split"]: r["count"] for r in m.groupBy("split").count().collect()}
    b = {r["split"]: r["n"] for r in shards.groupBy("split").agg(F.sum("n").alias("n")).collect()}
    diff = {s: (a.get(s, 0), b.get(s, 0)) for s in set(a) | set(b) if a.get(s, 0) != b.get(s, 0)}
    return result("C14_shard_count", not diff, len(diff), 0, str(diff) if diff else "")
