"""J1 (phần Colab): gộp embedding từ `landing/_colab/kind=embedding/` vào `<catalog>.silver.embeddings` (đề tài §6.3 J1,
§6.7). Colab không ghi thẳng vào lake; chỉ phần đã qua kiểm tra ở đây mới vào silver.

Mỗi thư mục `pv=…/backbone=…/` (notebook colab/embedding.ipynb ghi) chỉ được gộp khi:
- `_manifest.json` có `kind` = embedding, `complete` = true (chạy đủ mọi shard, không phải LIMIT_SHARDS);
- SHA256 của `part-000.parquet` bằng `parquet_sha256`; số dòng = `n`, `image_id` không trùng, mọi vector đủ `dim`;
- SHA256 danh sách `image_id` đã sắp bằng `image_ids_sha256`;
- `preprocess_version`, `backbone_version` trong tệp khớp manifest và tên thư mục.
Sai một điều kiện thì bỏ qua cả thư mục và báo lý do (không gộp một phần). Kết quả smoke test (kind=embedding_smoke)
không bao giờ được gộp.
Khóa `(image_id, backbone_version, preprocess_version)`: chạy lại không tạo bản trùng; một lượt Colab mới
(parquet_sha256 khác) thay vector cũ của đúng backbone + preprocess_version đó; hai preprocess_version cùng tồn tại. Báo số ảnh không có trong `silver.image_preprocess` cùng preprocess_version.
    spark-submit spark/jobs/j1_colab.py
"""
import glob
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import pyarrow.parquet as pq
from pyspark.sql import SparkSession, functions as F

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

CATALOG = os.environ.get("ROP_CATALOG", "local")
LAKE = os.environ.get("LAKE_DIR", "work/lake")
TABLE = os.environ.get("EMBEDDINGS_TABLE", f"{CATALOG}.silver.embeddings")
SCHEMA = ("image_id string, backbone_version string, preprocess_version string, dim int, vec array<float>, "
          "pretrained boolean, parquet_sha256 string, colab_created_at string, merged_at timestamp")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check(run_dir):
    """→ (manifest, bảng pyarrow) nếu hợp lệ, hoặc (None, lý do)."""
    mpath, ppath = os.path.join(run_dir, "_manifest.json"), os.path.join(run_dir, "part-000.parquet")
    if not (os.path.exists(mpath) and os.path.exists(ppath)):
        return None, "thiếu _manifest.json hoặc part-000.parquet"
    m = json.load(open(mpath, encoding="utf-8"))
    if m.get("kind") != "embedding" or m.get("complete") is not True:
        return None, f"kind={m.get('kind')}, complete={m.get('complete')}"
    parts = os.path.normpath(run_dir).split(os.sep)
    for k, v, got in (("pv", m.get("preprocess_version"), parts[-2]), ("backbone", m.get("backbone_version"), parts[-1])):
        if got != f"{k}={v}":
            return None, f"tên thư mục {got} không khớp {k}={v}"
    if sha256_file(ppath) != m.get("parquet_sha256"):
        return None, "SHA256 parquet khác manifest"
    t = pq.read_table(ppath, columns=["image_id", "backbone_version", "preprocess_version", "dim", "vec", "pretrained"])
    ids = t.column("image_id").to_pylist()
    if len(ids) != m.get("n") or len(set(ids)) != len(ids):
        return None, f"số dòng {len(ids)} / không trùng {len(set(ids))}, manifest n={m.get('n')}"
    if hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest() != m.get("image_ids_sha256"):
        return None, "SHA256 danh sách image_id khác manifest"
    for col, v in (("backbone_version", m["backbone_version"]), ("preprocess_version", m["preprocess_version"]),
                   ("dim", m.get("dim"))):
        if set(t.column(col).to_pylist()) != {v}:
            return None, f"cột {col} khác manifest ({v})"
    if any(x is None or len(x) != m["dim"] for x in t.column("vec").to_pylist()):
        return None, "có vector thiếu hoặc sai số chiều"
    return m, t


def runs(lake=LAKE):
    return sorted(glob.glob(os.path.join(lake, "landing", "_colab", "kind=embedding", "pv=*", "backbone=*")))


def merge(spark, m, t, table=TABLE):
    rows = t.to_pandas()
    rows["vec"] = rows["vec"].map(lambda v: [float(x) for x in v])
    rows["parquet_sha256"], rows["colab_created_at"] = m["parquet_sha256"], m.get("created_at")
    rows["merged_at"] = datetime.now(timezone.utc).replace(tzinfo=None)
    rows["dim"] = rows["dim"].astype("int32")
    src = spark.createDataFrame(rows[[c.split()[0] for c in SCHEMA.split(", ")]], SCHEMA)
    if not spark.catalog.tableExists(table):
        spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {table.rsplit('.', 1)[0]}")
        src.writeTo(table).create()
        return len(rows)
    src.createOrReplaceTempView("j1_emb")
    before = spark.table(table).where(F.col("parquet_sha256") == m["parquet_sha256"]).count()
    spark.sql(f"""MERGE INTO {table} t USING j1_emb s
                  ON t.image_id = s.image_id AND t.backbone_version = s.backbone_version
                     AND t.preprocess_version = s.preprocess_version
                  WHEN MATCHED AND t.parquet_sha256 <> s.parquet_sha256 THEN UPDATE SET *
                  WHEN NOT MATCHED THEN INSERT *""")
    return len(rows) - before


def main():
    spark = SparkSession.builder.appName("j1-colab").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    found = runs()
    if not found:
        print(f"không có đầu ra Colab ở {LAKE}/landing/_colab/kind=embedding/")
    for d in found:
        m, t = check(d)
        if m is None:
            print(f"BỎ QUA {d}: {t}")
            continue
        n = merge(spark, m, t)
        pre = f"{CATALOG}.silver.image_preprocess"
        if spark.catalog.tableExists(pre):
            ids = spark.table(TABLE).where((F.col("backbone_version") == m["backbone_version"])
                                           & (F.col("preprocess_version") == m["preprocess_version"])).select("image_id")
            known = spark.table(pre).where(F.col("preprocess_version") == m["preprocess_version"]).select(F.col("_id").alias("image_id"))
            extra, missing = ids.subtract(known).count(), known.subtract(ids).count()
        else:
            extra = missing = None
        print(f"{m['backbone_version']} {m['preprocess_version']}: {m['n']} vector, ghi mới/thay {n}; "
              f"không có trong silver: {extra}; ảnh silver chưa có vector: {missing}")
    if spark.catalog.tableExists(TABLE):
        spark.table(TABLE).groupBy("backbone_version", "preprocess_version").count().show(truncate=False)
    spark.stop()


if __name__ == "__main__":
    main()
