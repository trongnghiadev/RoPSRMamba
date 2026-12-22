"""J8: shard theo split, `gold.stats`, tag Iceberg `data_version` (đề tài §6.3 `J8_shard_tag`, §6.2, §6.6).

Chỉ chạy khi lần J7 gần nhất trên snapshot hiện hành của `gold.manifest` đạt hết (đọc `dq.results`); sai thì thoát mã 1.
1. Đóng shard tar (quy ước WebDataset, `spark/preprocess/shards.py`): mỗi split xếp theo `image_id`, SHARD_SIZE ảnh một
   shard (~300 MB với ảnh silver 512 px), mỗi mẫu `{image_id}.png` + `{image_id}.json` (nhãn, nguồn, nhóm, split; không có
   tên data_version, để cùng dữ liệu luôn cho cùng byte). Ghi vào thư mục tạm, đổi tên sang `shards/{data_version}/`
   chỉ sau khi C14 (số mẫu trong shard = số dòng manifest mỗi split) đạt.
2. `checksum` = sha256 của danh sách (split, shard, sha256 shard) đã sắp; cùng manifest + cùng ảnh silver → cùng checksum
   (E6). Snapshot đã có tag thì không tạo tag mới, chỉ báo tag cũ (chạy lại không sinh phiên bản trùng).
3. Tag `dv-YYYYMMDD-N` trên snapshot đó của `gold.manifest`; ghi `gold.stats` và `gold.data_versions`
   (tag, snapshot, checksum, số ảnh mỗi split, run J7, commit mã nguồn), `shards/{data_version}/manifest.json`.
    spark-submit spark/jobs/j8_shard_tag.py
"""
import hashlib
import json
import os
import shutil
import sys
import uuid
from datetime import datetime, timezone

import pandas as pd
from pyspark.sql import SparkSession, Window, functions as F, types as T

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from spark.contracts import checks as C  # noqa: E402
from spark.preprocess.shards import atomic_write, write_tar  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
LAKE = os.environ.get("LAKE_DIR", "work/lake")
MANIFEST = os.environ.get("MANIFEST_TABLE", f"{CATALOG}.gold.manifest")
DQ = os.environ.get("DQ_TABLE", f"{CATALOG}.dq.results")
SHARD_SIZE = 1000
SAMPLE_FIELDS = ["image_id", "split", "source", "split_group", "rop_binary", "rop_stage", "device", "eye", "preprocess_version"]
SHARDS = T.StructType([T.StructField("split", T.StringType()), T.StructField("shard", T.IntegerType()),
                       T.StructField("n", T.LongType()), T.StructField("sha256", T.StringType()),
                       T.StructField("first_id", T.StringType())])


def code_commit(root=ROOT):
    """Commit mã nguồn từ .git (container không có lệnh git)."""
    try:
        head = open(os.path.join(root, ".git", "HEAD")).read().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            p = os.path.join(root, ".git", ref)
            if os.path.exists(p):
                return open(p).read().strip()
            for line in open(os.path.join(root, ".git", "packed-refs")):
                if line.strip().endswith(ref):
                    return line.split()[0]
        return head
    except OSError:
        return None


def current_snapshot(spark, table):
    return spark.sql(f"SELECT snapshot_id FROM {table}.history WHERE is_current_ancestor "
                     "ORDER BY made_current_at DESC LIMIT 1").first()[0]


def contracts_passed(spark, dq, snap):
    """(đạt?, run_id) của lần J7 gần nhất trên snapshot `snap`."""
    if not spark.catalog.tableExists(dq):
        return False, None
    r = spark.table(dq).where(F.col("manifest_snapshot") == snap)
    last = r.groupBy("run_id").agg(F.max("checked_at").alias("t"), F.min(F.col("passed").cast("int")).alias("ok")) \
            .orderBy(F.desc("t")).first()
    return (bool(last and last["ok"] == 1), last["run_id"] if last else None)


def _shard_writer(lake, out_dir):
    def run(g):
        g = g.sort_values("image_id")
        split, shard = g["split"].iloc[0], int(g["shard"].iloc[0])
        members = []
        for row in g.itertuples(index=False):
            with open(os.path.join(lake, row.silver_uri), "rb") as f:
                members.append((f"{row.image_id}.png", f.read()))
            meta = {k: (None if pd.isna(getattr(row, k)) else getattr(row, k)) for k in SAMPLE_FIELDS}
            meta = {k: (int(v) if hasattr(v, "item") and not isinstance(v, str) else v) for k, v in meta.items()}
            members.append((f"{row.image_id}.json", json.dumps(meta, sort_keys=True).encode()))
        path = os.path.join(out_dir, f"split={split}", f"shard-{shard:06d}.tar")
        return pd.DataFrame([{"split": split, "shard": shard, "n": len(g), "sha256": write_tar(path, members),
                              "first_id": g["image_id"].iloc[0]}], columns=SHARDS.fieldNames())
    return run


def write_shards(m, lake, out_dir, shard_size=SHARD_SIZE):
    w = Window.partitionBy("split").orderBy("image_id")
    rows = m.select(*SAMPLE_FIELDS, "silver_uri").withColumn(
        "shard", ((F.row_number().over(w) - 1) / shard_size).cast("int"))
    return rows.groupBy("split", "shard").applyInPandas(_shard_writer(lake, out_dir), SHARDS)


def checksum(shards):
    items = sorted((s["split"], int(s["shard"]), s["sha256"]) for s in shards)
    return hashlib.sha256("\n".join(f"{a}/{b:06d}/{c}" for a, b, c in items).encode()).hexdigest()


def next_tag(existing, day):
    n = [int(t.rsplit("-", 1)[1]) for t in existing if t.startswith(f"dv-{day}-") and t.rsplit("-", 1)[1].isdigit()]
    return f"dv-{day}-{max(n, default=0) + 1}"


def stats(m, dv):
    dims = {"source": F.col("source"), "rop_binary": F.col("rop_binary").cast("string"),
            "rop_stage": F.coalesce(F.col("rop_stage").cast("string"), F.lit("null")),
            "device": F.coalesce("device", F.lit("null"))}
    parts = [m.groupBy("split", v.alias("value")).count().withColumn("dim", F.lit(k)) for k, v in dims.items()]
    out = parts[0]
    for p in parts[1:]:
        out = out.unionByName(p)
    return out.select(F.lit(dv).alias("data_version"), "split", "dim", "value", F.col("count").alias("n"))


def main():
    spark = SparkSession.builder.appName("j8-shard-tag").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    snap = current_snapshot(spark, MANIFEST)
    ok, run_id = contracts_passed(spark, DQ, snap)
    if not ok:
        print(f"DỪNG: chưa có lần J7 đạt trên snapshot {snap} (run gần nhất: {run_id}); không tạo shard, không tạo tag")
        spark.stop()
        sys.exit(1)
    refs = {r["name"]: r["snapshot_id"] for r in spark.sql(f"SELECT name, snapshot_id FROM {MANIFEST}.refs WHERE type = 'TAG'").collect()}
    tagged = [t for t, s in refs.items() if s == snap and t.startswith("dv-")]
    if tagged:
        print(f"snapshot {snap} đã có tag {sorted(tagged)}; không tạo phiên bản mới")
        spark.stop()
        return
    m = spark.read.option("snapshot-id", snap).table(MANIFEST).cache()
    staging = os.path.join(LAKE, "shards", f"_staging-{uuid.uuid4().hex[:8]}")
    shards = [r.asDict() for r in write_shards(m, LAKE, staging).collect()]
    c14 = C.shard_count(m, spark.createDataFrame(shards, SHARDS))
    if not c14["passed"]:
        shutil.rmtree(staging, ignore_errors=True)
        print(f"DỪNG: C14 sai {c14['detail']}; không tạo tag")
        spark.stop()
        sys.exit(1)
    now = datetime.now(timezone.utc)
    dv = next_tag(refs, now.strftime("%Y%m%d"))
    final = os.path.join(LAKE, "shards", dv)
    os.replace(staging, final)
    counts = {r["split"]: r["count"] for r in m.groupBy("split").count().collect()}
    first = m.first()
    info = {"data_version": dv, "manifest_snapshot": snap, "checksum": checksum(shards), "contract_run_id": run_id,
            "split_version": first.split_version, "preprocess_version": first.preprocess_version,
            "external_source": first.external_source, "counts": counts, "code_commit": code_commit(),
            "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "shards": sorted(({"uri": f"shards/{dv}/split={s['split']}/shard-{int(s['shard']):06d}.tar", **{k: s[k] for k in ("split", "shard", "n", "sha256")}}
                              for s in shards), key=lambda s: (s["split"], s["shard"]))}
    atomic_write(os.path.join(final, "manifest.json"), json.dumps(info, indent=1, sort_keys=True).encode())
    spark.sql(f"ALTER TABLE {MANIFEST} CREATE TAG `{dv}` AS OF VERSION {snap}")
    gold = MANIFEST.rsplit(".", 1)[0]
    st = stats(m, dv)
    if spark.catalog.tableExists(f"{gold}.stats"):
        st.writeTo(f"{gold}.stats").append()
    else:
        st.writeTo(f"{gold}.stats").create()
    row = spark.createDataFrame([(dv, snap, info["checksum"], run_id, info["split_version"], info["preprocess_version"],
                                  info["external_source"], json.dumps(counts, sort_keys=True), info["code_commit"],
                                  now.replace(tzinfo=None))],
                                "data_version string, manifest_snapshot long, checksum string, contract_run_id string, "
                                "split_version string, preprocess_version string, external_source string, counts string, "
                                "code_commit string, created_at timestamp")
    if spark.catalog.tableExists(f"{gold}.data_versions"):
        row.writeTo(f"{gold}.data_versions").append()
    else:
        row.writeTo(f"{gold}.data_versions").create()
    print(json.dumps({k: info[k] for k in ("data_version", "manifest_snapshot", "checksum", "counts", "contract_run_id")},
                     ensure_ascii=False))
    spark.stop()


if __name__ == "__main__":
    main()
