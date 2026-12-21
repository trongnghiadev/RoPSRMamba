"""Tính đáp án chuẩn cho các truy vấn đếm (Q1, Q4) trực tiếp từ tệp gốc.

Không đọc dump MongoDB hay bảng kê `_inspect/manifest.csv`: tự liệt kê tệp, tự băm SHA256,
tự lấy nhãn từ tên tệp / thư mục. Vì vậy kết quả độc lập với pipeline và dùng để kiểm
kết quả truy vấn Spark (spark/queries/check_answers.py) và thí nghiệm E19.

Chạy:  python -I tools/query_answers.py .            → ghi ref/query_answers.csv
"""
import csv
import datetime as dt
import hashlib
import os
import re
import sys
from collections import defaultdict

import pandas as pd

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
RAW = os.path.join(ROOT, "data", "raw")
IMG = (".jpg", ".jpeg", ".png", ".tif", ".tiff")


def files(base):
    for d, _, fs in os.walk(base):
        for f in sorted(fs):
            if f.lower().endswith(IMG):
                yield os.path.join(d, f)


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def ostrava():
    base = os.path.join(RAW, "ostrava", "extracted", "images_stack_without_captions")
    for p in files(base):
        name = os.path.basename(p)
        m = re.match(r"(\d{3})_.*_DG(\d+)_", name)
        yield p, "ostrava:" + m.group(1), "DG" + m.group(2)


def shenzhen():
    ids = pd.read_excel(os.path.join(RAW, "shenzhen", "zip information.xlsx"))
    pid = dict(zip(ids["img_name"], ids["ID"]))
    for p in files(os.path.join(RAW, "shenzhen", "extracted", "ROP dataset", "image")):
        name = os.path.basename(p)
        yield p, "shenzhen:%s" % pid[name], os.path.basename(os.path.dirname(p))


def rop_vl():
    for p in files(os.path.join(RAW, "rop_vl", "extracted", "Image")):
        yield p, "rop_vl:" + os.path.basename(p).split("_")[0], os.path.basename(os.path.dirname(p))


def farfum():
    for p in files(os.path.join(RAW, "farfum", "extracted")):
        yield p, "farfum:" + os.path.basename(os.path.dirname(p)), None


def hvdropdb():
    for p in files(os.path.join(RAW, "hvdropdb", "extracted")):
        folder = os.path.basename(os.path.dirname(p))
        if folder.lower().endswith("_masks"):
            continue  # mask phân đoạn, không phải ảnh
        label = folder.split("_")[-1] if folder.split("_")[-1] in ("Normal", "ROP") else None
        yield p, None, label


SOURCES = {"ostrava": ostrava, "shenzhen": shenzhen, "rop_vl": rop_vl, "farfum": farfum, "hvdropdb": hvdropdb}
today = dt.date.today().isoformat()
rows = []


def add(aid, query, source, metric, value, method):
    rows.append({"id": aid, "query": query, "source": source, "metric": metric, "value": value,
                 "method": method, "checked_by": "tools/query_answers.py", "checked_on": today})


all_sha = set()
for src, gen in SOURCES.items():
    labels = defaultdict(set)   # sha -> nhãn gốc khác nhau
    patients, n_files, dg13 = set(), 0, set()
    for p, patient, label in gen():
        n_files += 1
        h = sha256(p)
        all_sha.add(h)
        labels[h]  # đảm bảo có khóa kể cả khi nhãn rỗng
        if label is not None:
            labels[h].add(label)
        if patient:
            patients.add(patient)
        if label == "DG13":
            dg13.add(h)
    conflict = sum(1 for s in labels.values() if len(s) > 1)
    m = "liệt kê tệp + SHA256 trên data/raw"
    add(f"A01_{src}", "Q1", src, "files", n_files, m)
    add(f"A02_{src}", "Q1", src, "unique_images", len(labels), m)
    add(f"A03_{src}", "Q1", src, "patients", len(patients) if patients else "",
        "đếm mã bệnh nhân từ tên tệp/thư mục/xlsx gốc" if patients else "nguồn không có mã bệnh nhân")
    add(f"A04_{src}", "Q4", src, "exact_dup_label_conflict_images", conflict, "ảnh trùng SHA256 mang nhãn gốc khác nhau")
    if src == "ostrava":
        add("A05_ostrava", "Q1", src, "undefined_label_dg13_images", len(dg13), "tên tệp chứa DG13")
    print(src, n_files, len(labels), len(patients), conflict, flush=True)

add("A02_all", "Q1", "all", "unique_images", len(all_sha), "hợp SHA256 của 5 nguồn")
ov = pd.read_csv(os.path.join(RAW, "rop_vl", "_inspect", "overlap_shenzhen.csv"))
add("A06_cross", "Q4", "shenzhen|rop_vl", "cross_source_near_dup_pairs", len(ov),
    "khảo sát: tương quan mạch máu vùng trung tâm (KHAO_SAT_BO_DU_LIEU_ROP.md)")
add("A07_cross", "Q4", "shenzhen|rop_vl", "cross_source_pairs_label_differs", int((~ov["same_label"]).sum()),
    "khảo sát: so nhãn gốc từng cặp")

os.makedirs(os.path.join(ROOT, "ref"), exist_ok=True)
out = os.path.join(ROOT, "ref", "query_answers.csv")
with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print("wrote", out, len(rows), "rows")
