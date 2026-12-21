"""So kết quả Q1–Q10 (work/stats) với đáp án chuẩn ref/query_answers.csv và với MongoDB.

Sai lệch là lỗi (thoát mã 1), không phải số đo. Chạy sau run_all.py:
    spark-submit spark/queries/check_answers.py
"""
import csv
import os
import sys

from pymongo import MongoClient
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

STATS = os.environ.get("STATS_DIR", "work/stats")
spark = SparkSession.builder.appName("check-answers").getOrCreate()
spark.sparkContext.setLogLevel("ERROR")
db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))["rop_ops"]
ref = {r["id"]: r for r in csv.DictReader(open("ref/query_answers.csv", encoding="utf-8"))}
fails = []


def check(name, got, want):
    ok = str(got) == str(want)
    print(("PASS " if ok else "FAIL ") + f"{name}: {got} (đáp án {want})")
    if not ok:
        fails.append(name)


def stat(name):
    return spark.read.parquet(os.path.join(STATS, name))


# Q1 — đếm theo nguồn
q1 = {r["source"]: r for r in stat("q01_counts").where("status = 'all'").collect()}
for src in ("ostrava", "shenzhen", "rop_vl", "farfum", "hvdropdb"):
    check(f"Q1 {src} số tệp", q1[src]["files"], ref[f"A01_{src}"]["value"])
    check(f"Q1 {src} số ảnh khác nhau", q1[src]["images"], ref[f"A02_{src}"]["value"])
    want_p = ref[f"A03_{src}"]["value"] or 0          # nguồn không có mã bệnh nhân → 0
    check(f"Q1 {src} số bệnh nhân", q1[src]["patients"], want_p)
for d in db.datasets.find({}, {"name": 1, "num_cases": 1}):
    check(f"Q1 {d['name']} số ca khám (khảo sát)", q1[d["name"]]["cases"], d["num_cases"])
check("Q1 tổng số ảnh khác nhau", sum(r["images"] for r in q1.values()), ref["A02_all"]["value"])
dg13 = db.images.count_documents({"source": "ostrava", "exclude_reason": "undefined_label_code_DG13"})
check("Q1 ostrava ảnh mã DG13", dg13, ref["A05_ostrava"]["value"])

# Q4 — trùng lặp
conf = {r["source"]: r["count"] for r in stat("q04_duplicates_2").collect()}
for src in ("ostrava", "shenzhen", "rop_vl", "farfum", "hvdropdb"):
    check(f"Q4 {src} ảnh trùng mâu thuẫn nhãn", conf.get(src, 0), ref[f"A04_{src}"]["value"])
cross = stat("q04_duplicates_1").where(F.array_contains("sources", "shenzhen") & F.array_contains("sources", "rop_vl"))
check("Q4 cặp trùng Shenzhen ↔ ROP-VL", cross.count(), ref["A06_cross"]["value"])
check("Q4 cặp trùng khác nhãn", cross.where("label_conflict").count(), ref["A07_cross"]["value"])

# Q6 — số lượt khám Ostrava khớp số đếm trong khảo sát (datasets)
q6 = {r["source"]: r for r in stat("q06_followup").collect()}
ds = db.datasets.find_one({"_id": "ds_ostrava"})
check("Q6 ostrava số bệnh nhân", q6["ostrava"]["patients"], ds["num_patients"])
check("Q6 ostrava số lượt khám", q6["ostrava"]["cases"], ds["num_cases"])

# Q9 — phép AND bit trên LongType cho cùng danh sách với $bitsAllSet
holders = stat("q09_permissions_1")
for bit, flt in ((13, {"org_id": "org_shenzhen"}), (6, {"status": "active"})):
    sp = holders.where(F.col(f"bit_{bit}"))
    for k, v in flt.items():
        sp = sp.where(F.col(k) == v)
    got = sorted(r["_id"] for r in sp.collect())
    want = sorted(u["_id"] for u in db.users.find(dict(flt, effective_mask={"$bitsAllSet": [bit]}), {"_id": 1}))
    check(f"Q9 bit {bit} {flt}", got, want)

# Q10 — tổng job khớp MongoDB
check("Q10 tổng số job", sum(r["jobs"] for r in stat("q10_activity_1").collect()), db.jobs.count_documents({}))

print(f"\n{'Tất cả đạt' if not fails else str(len(fails)) + ' mục sai'}.")
spark.stop()
sys.exit(1 if fails else 0)
