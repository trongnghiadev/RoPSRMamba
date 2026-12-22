"""J5: tiền xử lý ảnh silver (spark/preprocess/transform.py) cho mọi ảnh trong `<catalog>.bronze.images`.

Đầu ra (prototype: LAKE_DIR, mặc định work/lake, đóng vai s3://rop-lake-…/ theo bố cục §6.2):
- objects/silver/pv={pv}/{image_id}.png
- shards/pv={pv}/shard-{000000}.tar: WebDataset, mỗi mẫu `{image_id}.png` + `{image_id}.json` (nguồn, pv);
  ảnh xếp theo `_id`, SHARD_SIZE ảnh một shard; tar ghi mtime/uid/gid = 0 nên dựng lại cho cùng byte.
- `<catalog>.silver.image_preprocess`: `_id`, `source`, `preprocess_version`, `silver_uri`, `crop` [x, y, w, h],
  `scale`, `silver_sha256`, `flags` (`decode_failed`, `file_missing`, `fov_not_found`), `shard`.
- `<catalog>.silver.preprocess_shards`: `shard`, `uri`, `n`, `sha256`.
- shards/pv={pv}/manifest.json: pv, tham số, danh sách shard (uri, n, sha256); Colab kiểm SHA256 theo tệp này.
Mask phân đoạn HVDROPDB không nằm trong bronze.images nên không qua J5.
    spark-submit spark/jobs/j5_preprocess.py
"""
import hashlib
import io
import json
import os
import sys
import tarfile

import pandas as pd
from pyspark.sql import SparkSession, Window, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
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
                        o = preprocess(f.read())
                except OSError:
                    o = {"png": None, "crop": None, "scale": None, "flags": ["file_missing"]}
                uri = sha = None
                if o["png"] is not None:
                    rel = silver_rel(pv, i)
                    dst = os.path.join(lake, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst + ".tmp", "wb") as f:
                        f.write(o["png"])
                    os.replace(dst + ".tmp", dst)                  # không để lại tệp ghi dở
                    uri, sha = rel, hashlib.sha256(o["png"]).hexdigest()
                rows.append({"_id": i, "source": src, "preprocess_version": pv, "silver_uri": uri, "crop": o["crop"],
                             "scale": o["scale"], "silver_sha256": sha, "flags": o["flags"]})
            yield pd.DataFrame(rows, columns=OUT.fieldNames())
    return run


def write_tar(path, members):
    """members: [(tên, bytes)] theo thứ tự; tar xác định (mtime/uid/gid 0, không tên người dùng)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with tarfile.open(path + ".tmp", "w", format=tarfile.USTAR_FORMAT) as t:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname = len(data), 0, 0o644, 0, 0, "", ""
            t.addfile(ti, io.BytesIO(data))
    os.replace(path + ".tmp", path)
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _shards(lake, pv):
    def run(it):
        for pdf in it:
            out = []
            for shard, g in pdf.groupby("shard"):
                members = []
                for i, src, uri in zip(g["_id"], g["source"], g["silver_uri"]):
                    with open(os.path.join(lake, uri), "rb") as f:
                        members.append((f"{i}.png", f.read()))
                    members.append((f"{i}.json", json.dumps({"image_id": i, "source": src, "preprocess_version": pv},
                                                            sort_keys=True).encode()))
                rel = f"shards/pv={pv}/shard-{int(shard):06d}.tar"
                out.append({"shard": int(shard), "uri": rel, "n": len(g), "sha256": write_tar(os.path.join(lake, rel), members)})
            yield pd.DataFrame(out, columns=SHARDS.fieldNames())
    return run


def build(spark, images, raw=RAW, lake=LAKE, pv=PREPROCESS_VERSION, partitions=16, shard_size=SHARD_SIZE):
    src = images.select("_id", "source", "source_path").repartition(partitions, "_id")
    pre = src.mapInPandas(_images(raw, lake, pv), OUT).cache()
    ok = pre.where("silver_uri IS NOT NULL")
    shard = ok.select("_id", ((F.row_number().over(Window.orderBy("_id")) - 1) / shard_size).cast("int").alias("shard"))
    pre = pre.join(shard, "_id", "left")
    shards = (pre.where("shard IS NOT NULL").select("_id", "source", "silver_uri", "shard")
              .repartition("shard").sortWithinPartitions("shard", "_id").mapInPandas(_shards(lake, pv), SHARDS))
    return pre, shards


def write_manifest(lake, pv, shards):
    """shards: [{shard, uri, n, sha256}] → shards/pv={pv}/manifest.json (xác định: sắp theo shard, sort_keys)."""
    m = {"preprocess_version": pv, "params": PARAMS, "n": sum(s["n"] for s in shards),
         "shards": sorted(({k: s[k] for k in ("shard", "uri", "n", "sha256")} for s in shards), key=lambda s: s["shard"])}
    path = os.path.join(lake, f"shards/pv={pv}/manifest.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1, sort_keys=True)
    os.replace(path + ".tmp", path)
    return m


def main():
    spark = SparkSession.builder.appName("j5-preprocess").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    pre, shards = build(spark, spark.table(f"{CATALOG}.bronze.images"))
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG}.silver")
    pre.writeTo(f"{CATALOG}.silver.image_preprocess").tableProperty("rop.preprocess_params", json.dumps(PARAMS)).createOrReplace()
    shards.writeTo(f"{CATALOG}.silver.preprocess_shards").createOrReplace()
    t, s = spark.table(f"{CATALOG}.silver.image_preprocess"), spark.table(f"{CATALOG}.silver.preprocess_shards")
    write_manifest(LAKE, PREPROCESS_VERSION, [r.asDict() for r in s.collect()])
    flags = {r["f"]: r["count"] for r in t.select(F.explode("flags").alias("f")).groupBy("f").count().collect()}
    print(f"silver {PREPROCESS_VERSION}: {t.where('silver_uri IS NOT NULL').count()}/{t.count()} ảnh; cờ {flags}; "
          f"{s.count()} shard, {s.agg(F.sum('n')).first()[0]} mẫu")
    spark.stop()


if __name__ == "__main__":
    main()
