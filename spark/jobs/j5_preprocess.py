"""J5: tiền xử lý ảnh silver (spark/preprocess/transform.py) cho mọi ảnh trong `<catalog>.bronze.images`.

Đầu ra (prototype: LAKE_DIR, mặc định work/lake, đóng vai s3://rop-lake-…/ theo bố cục §6.2):
- objects/silver/pv={pv}/{image_id}.png
- shards/pv={pv}/shard-{000000}.tar: WebDataset, mỗi mẫu `{image_id}.png` + `{image_id}.json` (nguồn, pv);
  ảnh xếp theo `_id`, SHARD_SIZE ảnh một shard; tar ghi mtime/uid/gid = 0 nên dựng lại cho cùng byte.
- `<catalog>.silver.image_preprocess`: `_id`, `source`, `preprocess_version`, `silver_uri`, `crop` [x, y, w, h],
  `scale`, `silver_sha256`, `flags` (`decode_failed`, `file_missing`, `fov_not_found`,
  `preprocess_failed:<lỗi>`), `shard`.
- `<catalog>.silver.preprocess_shards`: `shard`, `uri`, `n`, `sha256`.
- shards/pv={pv}/manifest.json: pv, tham số, danh sách shard (uri, n, sha256); Colab kiểm SHA256 theo tệp này.
Bảng riêng `silver.image_preprocess` (đề tài §6.3 ghi vào `silver.images`): J5 chỉ góp các cột tiền xử lý; ghép với QC
(J3), dedup (J4) và nhãn (J2) thành `silver.images` là bước sau. Mask phân đoạn HVDROPDB máy Neo (§6.11) không nằm trong
bronze.images nên chưa qua J5.

Bản prototype chạy một máy: executor đọc ảnh gốc và ghi ảnh silver/shard vào đĩa cục bộ, manifest ghi ở driver. Chạy trên
Glue cần đổi sang S3 (đọc landing, ghi objects/silver và shards bằng boto3/fsspec) và dọn ảnh/shard của lần chạy cũ.
    spark-submit spark/jobs/j5_preprocess.py
"""
import hashlib
import json
import os
import sys

import pandas as pd
from pyspark.sql import SparkSession, Window, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.preprocess.shards import atomic_write, write_manifest, write_tar  # noqa: E402
from spark.preprocess.transform import PARAMS, PREPROCESS_VERSION, preprocess  # noqa: E402
from spark.qc.paths import local_path  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
RAW = os.environ.get("RAW_DIR", "data/raw")
LAKE = os.environ.get("LAKE_DIR", "work/lake")
SHARD_SIZE = 1000
OUT = T.StructType([
    T.StructField("_id", T.StringType()), T.StructField("source", T.StringType()),
    T.StructField("preprocess_version", T.StringType()), T.StructField("silver_uri", T.StringType()),
    T.StructField("crop", T.ArrayType(T.IntegerType())), T.StructField("scale", T.DoubleType()),
    T.StructField("silver_sha256", T.StringType()), T.StructField("flags", T.ArrayType(T.StringType())),
])
SHARDS = T.StructType([T.StructField("shard", T.IntegerType()), T.StructField("uri", T.StringType()),
                       T.StructField("n", T.IntegerType()), T.StructField("sha256", T.StringType())])


def silver_rel(pv, image_id):
    return f"objects/silver/pv={pv}/{image_id}.png"


def _images(raw, lake, pv):
    def run(it):
        for pdf in it:
            rows = []
            for i, src, sp in zip(pdf["_id"], pdf["source"], pdf["source_path"]):
                try:
                    with open(local_path(raw, src, sp), "rb") as f:
                        data = f.read()
                except OSError:
                    data = None
                if data is None:
                    o = {"png": None, "crop": None, "scale": None, "flags": ["file_missing"]}
                else:
                    try:
                        o = preprocess(data)
                    except Exception as e:                         # một ảnh lỗi không làm hỏng cả job
                        o = {"png": None, "crop": None, "scale": None, "flags": [f"preprocess_failed:{type(e).__name__}"]}
                uri = sha = None
                if o["png"] is not None:
                    rel = silver_rel(pv, i)
                    atomic_write(os.path.join(lake, rel), o["png"])
                    uri, sha = rel, hashlib.sha256(o["png"]).hexdigest()
                rows.append({"_id": i, "source": src, "preprocess_version": pv, "silver_uri": uri, "crop": o["crop"],
                             "scale": o["scale"], "silver_sha256": sha, "flags": o["flags"]})
            yield pd.DataFrame(rows, columns=OUT.fieldNames())
    return run


def _shards(lake, pv):
    def run(g):
        """Một nhóm = đúng một shard (groupBy + applyInPandas), dù shard lớn hơn lô Arrow."""
        g = g.sort_values("_id")
        shard = int(g["shard"].iloc[0])
        members = []
        for i, src, uri in zip(g["_id"], g["source"], g["silver_uri"]):
            with open(os.path.join(lake, uri), "rb") as f:
                members.append((f"{i}.png", f.read()))
            members.append((f"{i}.json", json.dumps({"image_id": i, "source": src, "preprocess_version": pv},
                                                    sort_keys=True).encode()))
        rel = f"shards/pv={pv}/shard-{shard:06d}.tar"
        return pd.DataFrame([{"shard": shard, "uri": rel, "n": len(g), "sha256": write_tar(os.path.join(lake, rel), members)}],
                            columns=SHARDS.fieldNames())
    return run


def build(spark, images, raw=RAW, lake=LAKE, pv=PREPROCESS_VERSION, partitions=16, shard_size=SHARD_SIZE):
    src = images.select("_id", "source", "source_path").repartition(partitions, "_id")
    pre = src.mapInPandas(_images(raw, lake, pv), OUT).cache()
    ok = pre.where("silver_uri IS NOT NULL")
    shard = ok.select("_id", ((F.row_number().over(Window.orderBy("_id")) - 1) / shard_size).cast("int").alias("shard"))
    pre = pre.join(shard, "_id", "left")
    shards = (pre.where("shard IS NOT NULL").select("_id", "source", "silver_uri", "shard")
              .groupBy("shard").applyInPandas(_shards(lake, pv), SHARDS))
    return pre, shards


def main():
    spark = SparkSession.builder.appName("j5-preprocess").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    pre, shards = build(spark, spark.table(f"{CATALOG}.bronze.images"))
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG}.silver")
    pre.writeTo(f"{CATALOG}.silver.image_preprocess").tableProperty("rop.preprocess_params", json.dumps(PARAMS)).createOrReplace()
    shards.writeTo(f"{CATALOG}.silver.preprocess_shards").createOrReplace()
    t, s = spark.table(f"{CATALOG}.silver.image_preprocess"), spark.table(f"{CATALOG}.silver.preprocess_shards")
    write_manifest(LAKE, PREPROCESS_VERSION, PARAMS, [r.asDict() for r in s.collect()])
    flags = {r["f"]: r["count"] for r in t.select(F.explode("flags").alias("f")).groupBy("f").count().collect()}
    print(f"silver {PREPROCESS_VERSION}: {t.where('silver_uri IS NOT NULL').count()}/{t.count()} ảnh; cờ {flags}; "
          f"{s.count()} shard, {s.agg(F.sum('n')).first()[0]} mẫu")
    spark.stop()


if __name__ == "__main__":
    main()
