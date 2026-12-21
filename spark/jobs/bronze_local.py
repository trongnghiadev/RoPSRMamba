"""Dựng bảng bronze cục bộ `local.bronze.raw_files` từ tệp gốc trong data/raw (vai trò landing/ trên prototype).

Một dòng cho mỗi tệp, giữ nguyên giá trị như nguồn ghi (tên tệp, bảng metadata gốc, đặc tính kỹ thuật
đo từ tệp trong `_inspect/manifest.csv`). Không sửa gì ở đây: mọi sửa đổi do spark/repair/run.py làm
và ghi vào dq.repairs.
    spark-submit spark/jobs/bronze_local.py
"""
import os
import re

import pandas as pd
from pyspark.sql import SparkSession

RAW = os.environ.get("RAW_DIR", "data/raw")
COLS = ["source", "source_path", "sha256", "ext", "fmt", "bytes", "width", "height", "exif_n", "device_raw",
        "patient_raw", "series", "label_raw", "plus_raw", "sex_name", "sex_table", "ga_table", "bw_table",
        "pma_name", "pma_table", "dob_table", "is_mask", "mask_levels"]


def ext(p):
    return os.path.splitext(p)[1].lower().lstrip(".")


def row(**kw):
    return {c: kw.get(c) for c in COLS}


def ostrava():
    m = pd.read_csv(f"{RAW}/ostrava/_inspect/manifest.csv", dtype={"patient": str, "series": str})
    t = pd.read_excel(f"{RAW}/ostrava/extracted/infant_retinal_database_info.xlsx")
    t.columns = ["id", "sex", "ga", "bw", "pa", "dg", "pf", "dev", "ser"]
    t = t.set_index(["id", "ser"])
    pat = re.compile(r"(\d+)_([FM])_GA(\d+)_BW(\d+)_PA(\d+)_DG(\d+)_PF(\d+)_D(\d+)_S(\d+)_")
    for r in m.itertuples():
        g = pat.match(r.file).groups()
        x = t.loc[(int(r.patient), int(r.series))]
        yield row(source="ostrava", source_path=r.rel, sha256=r.sha256, ext=ext(r.file), fmt=str(r.fmt).lower(),
                  bytes=int(r.bytes), width=int(r.width), height=int(r.height), exif_n=int(r.exif_n), device_raw="D" + g[7],
                  patient_raw=r.patient, series=int(r.series), label_raw="DG" + g[5], plus_raw="PF" + g[6],
                  sex_name=g[1], sex_table=str(x.sex), ga_table=float(x.ga), bw_table=float(x.bw),
                  pma_name=float(g[4]), pma_table=float(x.pa), is_mask=False)


def shenzhen():
    m = pd.read_csv(f"{RAW}/shenzhen/_inspect/manifest.csv")
    x = pd.read_excel(f"{RAW}/shenzhen/zip information.xlsx", sheet_name=None)
    s1, s2 = x["Sheet1"].set_index("img_name"), x["Sheet2"].set_index("ID")
    for r in m.itertuples():
        pid = int(s1.loc[r.file].ID)
        q = s2.loc[pid]
        ga = float(q["Gestational age at birth(week)"]) + float(q["Gestational age at birth(day)"] if pd.notna(q["Gestational age at birth(day)"]) else 0) / 7
        bw = q["Birth weight(g)"]
        yield row(source="shenzhen", source_path=f"{r.cls}/{r.file}", sha256=r.sha256, ext=ext(r.file), fmt=str(r.fmt).lower(),
                  bytes=int(r.bytes), width=int(r.width), height=int(r.height), exif_n=0, patient_raw=str(pid),
                  label_raw=r.cls, sex_table=q.Gender, ga_table=round(ga, 2), bw_table=float(bw) if pd.notna(bw) else None,
                  is_mask=False)


def farfum():
    m = pd.read_csv(f"{RAW}/farfum/_inspect/manifest.csv")
    lab = pd.read_csv(f"{RAW}/farfum/_meta/dataset_labels.csv").set_index(["id", "image_name"])
    det = pd.read_csv(f"{RAW}/farfum/_meta/dataset_details.csv").set_index("id")
    for r in m.itertuples():
        d = det.loc[r.pid]
        yield row(source="farfum", source_path=f"{r.pid}/{r.file}", sha256=r.sha256, ext=ext(r.file), fmt=str(r.fmt).lower(),
                  bytes=int(r.bytes), width=int(r.width), height=int(r.height), exif_n=int(r.exif_n), device_raw="RetCam3",
                  patient_raw=r.pid, label_raw=str(int(lab.loc[(r.pid, r.image_name)].label)), sex_table=d["Patient.Gender"],
                  ga_table=float(d["Patient.Gestation Age"]), bw_table=float(d["Patient.BirthWeight"]),
                  dob_table=d["Patient.DateOfBirth"], is_mask=False)


def hvdropdb():
    m = pd.read_csv(f"{RAW}/hvdropdb/_inspect/manifest.csv")
    for r in m.itertuples():
        levels = int(r.mask_values) if bool(r.is_mask) and pd.notna(r.mask_values) else None  # số mức xám của mask
        yield row(source="hvdropdb", source_path=r.rel, sha256=r.sha256, ext=ext(r.file), fmt=str(r.fmt).lower(),
                  bytes=int(r.bytes), width=int(r.width), height=int(r.height), exif_n=0, device_raw=r.camera,
                  label_raw=r.folder if r.subset == "cls" else None, is_mask=bool(r.is_mask), mask_levels=levels)


def rop_vl():
    m = pd.read_csv(f"{RAW}/rop_vl/_inspect/manifest.csv")
    info = pd.read_excel(f"{RAW}/rop_vl/extracted/img_info.xlsx").set_index("image")
    for r in m.itertuples():
        q = info.loc[r.file]
        yield row(source="rop_vl", source_path=f"{r.cls}/{r.file}", sha256=r.sha256, ext=ext(r.file), fmt=str(r.fmt).lower(),
                  bytes=int(r.bytes), width=int(r.width), height=int(r.height), exif_n=0, patient_raw=str(r.pid),
                  label_raw=r.cls, sex_table=q.gender, ga_table=float(q.gestational_age), bw_table=float(q.birth_weight),
                  is_mask=False)


def main():
    spark = SparkSession.builder.appName("bronze-local").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    rows = [r for gen in (ostrava, shenzhen, farfum, hvdropdb, rop_vl) for r in gen()]
    pdf = pd.DataFrame(rows, columns=COLS).astype({"series": "Int64", "mask_levels": "Int64"})
    spark.sql("CREATE NAMESPACE IF NOT EXISTS local.bronze")
    spark.createDataFrame(pdf.astype(object).where(pdf.notna(), None)).writeTo("local.bronze.raw_files").createOrReplace()
    # Cặp trùng gần giữa nguồn (kết quả khảo sát bằng tương quan mạch máu; trên AWS do J4 sinh ra)
    ov = pd.read_csv(f"{RAW}/rop_vl/_inspect/overlap_shenzhen.csv")[["ropvl", "shz", "corr"]]
    spark.createDataFrame(ov).writeTo("local.bronze.cross_source_pairs").createOrReplace()
    print("bronze.raw_files:", spark.table("local.bronze.raw_files").count(), "dòng;",
          spark.table("local.bronze.raw_files").groupBy("source").count().orderBy("source").collect())
    spark.stop()


if __name__ == "__main__":
    main()
