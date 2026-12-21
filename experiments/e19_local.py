"""E19 bản cục bộ (đề tài §7.1): cùng bộ câu hỏi đếm (Q1, Q4 có trong ref/query_answers.csv) trả lời theo 2 cách.

  (A) không pipeline: đọc thẳng thư mục ảnh và bảng nhãn gốc bằng Pandas, đếm dòng; không khử trùng,
      không hợp nhất nhãn, không đối chiếu giữa nguồn (cách làm của người không có pipeline)
  (B) có pipeline: truy vấn Q1, Q4 bằng PySpark trên MongoDB đã nạp và sửa (spark/queries/queries.py)

So với đáp án chuẩn: sai số tương đối |trả lời − đáp án| / đáp án (đáp án 0 → sai số tuyệt đối).
Bản này chỉ có câu hỏi đếm ở 1×; 5 truy vấn dashboard và 10× làm khi có Athena.

    python3 -m experiments.e19_local
"""
import csv
import os
import re

import pandas as pd
from pymongo import MongoClient
from pyspark.sql import functions as F

from experiments.bench import Bench, print_table
from spark.common.mongo import session
from spark.queries import queries as Q

RAW = "data/raw"
IMG = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
SOURCES = ("ostrava", "shenzhen", "rop_vl", "farfum", "hvdropdb")


def listing(base):
    return [os.path.join(d, f) for d, _, fs in os.walk(base) for f in fs if f.lower().endswith(IMG)]


def naive_tables():
    """Mỗi nguồn một DataFrame (path, patient, label) như đọc tay từ tệp gốc."""
    out = {}
    p = listing(f"{RAW}/ostrava/extracted/images_stack_without_captions")
    m = [re.match(r"(\d{3})_.*_DG(\d+)_", os.path.basename(x)) for x in p]
    out["ostrava"] = pd.DataFrame({"path": p, "patient": [x.group(1) for x in m], "label": ["DG" + x.group(2) for x in m]})
    ids = pd.read_excel(f"{RAW}/shenzhen/zip information.xlsx")
    p = listing(f"{RAW}/shenzhen/extracted/ROP dataset/image")
    df = pd.DataFrame({"path": p, "img_name": [os.path.basename(x) for x in p],
                       "label": [os.path.basename(os.path.dirname(x)) for x in p]})
    out["shenzhen"] = df.merge(ids[["img_name", "ID"]], on="img_name", how="left").rename(columns={"ID": "patient"})
    p = listing(f"{RAW}/rop_vl/extracted/Image")
    out["rop_vl"] = pd.DataFrame({"path": p, "patient": [os.path.basename(x).split("_")[0] for x in p],
                                  "label": [os.path.basename(os.path.dirname(x)) for x in p]})
    p = listing(f"{RAW}/farfum/extracted")
    out["farfum"] = pd.DataFrame({"path": p, "patient": [os.path.basename(os.path.dirname(x)) for x in p], "label": None})
    p = [x for x in listing(f"{RAW}/hvdropdb/extracted") if not os.path.dirname(x).lower().endswith("_masks")]
    out["hvdropdb"] = pd.DataFrame({"path": p, "patient": None, "label": None})
    return out


def answer_a():
    t = naive_tables()
    a = {}
    for s, df in t.items():
        a[f"A01_{s}"] = len(df)
        a[f"A02_{s}"] = len(df)                       # không khử trùng: mỗi tệp là một ảnh
        a[f"A03_{s}"] = df.patient.nunique() if df.patient.notna().any() else 0
        a[f"A04_{s}"] = 0                             # không băm nên không thấy ảnh trùng mâu thuẫn nhãn
    a["A05_ostrava"] = int((t["ostrava"].label == "DG13").sum())
    a["A02_all"] = sum(len(df) for df in t.values())
    a["A06_cross"] = 0                                # không đối chiếu giữa nguồn
    a["A07_cross"] = 0
    return a


def answer_b(spark, db):
    q1 = {r["source"]: r for r in Q.q01_counts(spark).where("status = 'all'").collect()}
    multi, conflict = Q.q04_duplicates(spark)
    conf = {r["source"]: r["count"] for r in conflict.collect()}
    cross = multi.where(F.array_contains("sources", "shenzhen") & F.array_contains("sources", "rop_vl")).cache()
    a = {}
    for s in SOURCES:
        a[f"A01_{s}"] = q1[s]["files"]
        a[f"A02_{s}"] = q1[s]["images"]
        a[f"A03_{s}"] = q1[s]["patients"]
        a[f"A04_{s}"] = conf.get(s, 0)
    a["A05_ostrava"] = db.images.count_documents({"source": "ostrava", "exclude_reason": "undefined_label_code_DG13"})
    a["A02_all"] = sum(r["images"] for r in q1.values())
    a["A06_cross"] = cross.count()
    a["A07_cross"] = cross.where("label_conflict").count()
    cross.unpersist()
    return a


def error(got, want):
    want = float(want or 0)
    return abs(got - want) / want if want else abs(got - want)


def main():
    ref = {r["id"]: r for r in csv.DictReader(open("ref/query_answers.csv", encoding="utf-8"))}
    spark = session("e19-local")
    spark.sparkContext.setLogLevel("ERROR")
    db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")).rop_ops
    b = Bench("E19", "1x", note="câu hỏi đếm Q1, Q4; đáp án ref/query_answers.csv")
    got = {}

    def run(kind):
        got[kind] = answer_a() if kind == "A_khong_pipeline" else answer_b(spark, db)
        errs = [error(got[kind][k], ref[k]["value"]) for k in got[kind]]
        return {"rows_out": len(errs), "wrong": sum(e > 0 for e in errs)}
    for kind in ("A_khong_pipeline", "B_pipeline"):
        b.measure(kind, lambda k=kind: run(k))
    rows = []
    for k in got["B_pipeline"]:
        want = ref[k]["value"] or 0
        rows.append({"id": k, "metric": ref[k]["metric"], "dap_an": want,
                     "A": got["A_khong_pipeline"][k], "sai_so_A": round(error(got["A_khong_pipeline"][k], want), 4),
                     "B": got["B_pipeline"][k], "sai_so_B": round(error(got["B_pipeline"][k], want), 4)})
    os.makedirs("work/stats/bench", exist_ok=True)
    pd.DataFrame(rows).to_csv("work/stats/bench/E19_answers.csv", index=False, encoding="utf-8")
    print_table([r for r in rows if r["sai_so_A"] or r["sai_so_B"]])
    print()
    s = b.summary()
    for r in s:
        r["wrong"] = next(x["wrong"] for x in b.rows if x["config"] == r["config"])
    print_table(s)
    spark.stop()


if __name__ == "__main__":
    main()
