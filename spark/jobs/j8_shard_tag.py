"""J8: shard theo split, `gold.stats`, tag Iceberg `data_version` (đề tài §6.3 `J8_shard_tag`, §6.2, §6.6).

Chỉ chạy khi lần J7 gần nhất trên snapshot hiện hành của `gold.manifest` đạt hết (đọc `dq.results`); sai thì thoát mã 1.
1. Đóng shard tar (quy ước WebDataset, `spark/preprocess/shards.py`): mỗi split xếp theo `image_id`, chia đều thành
   max(1, round(N / SHARD_SIZE)) shard (500–1 500 ảnh, ~200–420 MB với ảnh silver 512 px, trong khoảng 200–500 MB của
   §6.3; split `test_external` cũng có thư mục riêng), mỗi mẫu `{image_id}.png` + `{image_id}.json` (nhãn, nguồn, nhóm, split; không có
   tên data_version, để cùng dữ liệu luôn cho cùng byte). Ghi vào thư mục tạm, đổi tên sang `shards/{data_version}/`
   chỉ sau khi C14 (số ảnh đếm lại trong từng tệp tar = số dòng manifest mỗi split) đạt.
2. `checksum` = sha256 của danh sách (split, shard, sha256 shard) đã sắp; cùng manifest + cùng ảnh silver → cùng checksum
   (E6). Snapshot đã có tag thì không tạo tag mới, chỉ báo tag cũ (chạy lại không sinh phiên bản trùng).
3. Ghi `shards/{data_version}/manifest.json`, `gold.stats` (phân bố nguồn/nhãn/giai đoạn/thiết bị/QC theo split) và
   `gold.data_versions` (tag, snapshot, checksum, số ảnh mỗi split, run J7, commit mã nguồn), **tạo tag sau cùng**
   (`dv-YYYYMMDD-N` trên snapshot đó). Chết giữa chừng thì chưa có tag: lần chạy lại xóa thư mục và các dòng dở của tên
   đó rồi làm lại. `code_commit` là HEAD của repo lúc chạy; chạy J8 sau khi đã commit mã.
    spark-submit spark/jobs/j8_shard_tag.py
"""
import hashlib
import json
import os
import shutil
import sys
import tarfile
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
INT_FIELDS = ("rop_binary", "rop_stage")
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
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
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
            for k in INT_FIELDS:                       # applyInPandas đổi cột int có null thành float64
                if meta[k] is not None:
                    meta[k] = int(meta[k])
            members.append((f"{row.image_id}.json", json.dumps(meta, sort_keys=True).encode()))
        path = os.path.join(out_dir, f"split={split}", f"shard-{shard:06d}.tar")
        sha = write_tar(path, members)
        with tarfile.open(path) as t:                  # đếm lại từ tệp đã ghi, cho C14
            n = sum(1 for x in t if x.name.endswith(".png"))
        return pd.DataFrame([{"split": split, "shard": shard, "n": n, "sha256": sha,
                              "first_id": g["image_id"].iloc[0]}], columns=SHARDS.fieldNames())
    return run


def write_shards(m, lake, out_dir, shard_size=SHARD_SIZE):
    """Mỗi split chia đều: k = max(1, round(N / shard_size)) shard, ảnh thứ r (từ 0, theo image_id) vào shard floor(r·k / N)."""
    w = Window.partitionBy("split").orderBy("image_id")
    n = F.count("*").over(Window.partitionBy("split"))
    k = F.greatest(F.lit(1), F.round(n / F.lit(shard_size)))
    rows = (m.select(*SAMPLE_FIELDS, "silver_uri")
            .withColumn("shard", F.floor((F.row_number().over(w) - 1) * k / n).cast("int")))
    return rows.groupBy("split", "shard").applyInPandas(_shard_writer(lake, out_dir), SHARDS)


def checksum(shards):
    items = sorted((s["split"], int(s["shard"]), s["sha256"]) for s in shards)
    return hashlib.sha256("\n".join(f"{a}/{b:06d}/{c}" for a, b, c in items).encode()).hexdigest()


def next_tag(existing, day):
    n = [int(t.rsplit("-", 1)[1]) for t in existing if t.startswith(f"dv-{day}-") and t.rsplit("-", 1)[1].isdigit()]
    return f"dv-{day}-{max(n, default=0) + 1}"


def stats(m, dv, qc_poor=None):
    """qc_poor: (image_id, qc_poor bool) — ảnh có cờ lỗi J3/J5; ảnh không có ở cả J3 lẫn J5 tính là kém. Khác C10 một
    chút: C10 tính kém cả khi chỉ thiếu dòng J3 (hiện không có ảnh nào như vậy)."""
    if qc_poor is not None:
        m = m.join(qc_poor, "image_id", "left")
    dims = {"source": F.col("source"), "rop_binary": F.col("rop_binary").cast("string"),
            "rop_stage": F.coalesce(F.col("rop_stage").cast("string"), F.lit("null")),
            "device": F.coalesce("device", F.lit("null"))}
    if qc_poor is not None:
        dims["qc_poor"] = F.coalesce(F.col("qc_poor"), F.lit(True)).cast("string")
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
    gold = MANIFEST.rsplit(".", 1)[0]
    tagged = [t for t, s in refs.items() if s == snap and t.startswith("dv-")]
    if tagged:
        print(f"snapshot {snap} đã có tag {sorted(tagged)}; không tạo phiên bản mới")
        spark.stop()
        return
    m = spark.read.option("snapshot-id", snap).table(MANIFEST).cache()
    now = datetime.now(timezone.utc)
    dv = next_tag(refs, now.strftime("%Y%m%d"))
    staging = os.path.join(LAKE, "shards", f"_staging-{uuid.uuid4().hex[:8]}")
    final = os.path.join(LAKE, "shards", dv)
    try:
        shards = [r.asDict() for r in write_shards(m, LAKE, staging).collect()]
        c14 = C.shard_count(m, spark.createDataFrame(shards, SHARDS))
        if not c14["passed"]:
            print(f"DỪNG: C14 sai {c14['detail']}; không tạo tag")
            spark.stop()
            sys.exit(1)
        shutil.rmtree(final, ignore_errors=True)       # thư mục dở của lần chạy chết trước khi tạo tag
        os.replace(staging, final)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    counts = {r["split"]: r["count"] for r in m.groupBy("split").count().collect()}
    first = m.first()
    info = {"data_version": dv, "manifest_snapshot": snap, "checksum": checksum(shards), "contract_run_id": run_id,
            "split_version": first.split_version, "preprocess_version": first.preprocess_version,
            "external_source": first.external_source, "counts": counts, "code_commit": code_commit(),
            "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "shards": sorted(({"uri": f"shards/{dv}/split={s['split']}/shard-{int(s['shard']):06d}.tar",
                               **{k: s[k] for k in ("split", "shard", "n", "sha256")}} for s in shards),
                             key=lambda s: (s["split"], s["shard"]))}
    atomic_write(os.path.join(final, "manifest.json"), json.dumps(info, indent=1, sort_keys=True).encode())
    qc = (spark.table(f"{CATALOG}.silver.image_qc").select(F.col("_id").alias("image_id"), F.col("flags").alias("f3"))
          .join(spark.table(f"{CATALOG}.silver.image_preprocess").select(F.col("_id").alias("image_id"), F.col("flags").alias("f5")),
                "image_id", "full")
          .select("image_id", F.exists(F.concat(F.coalesce("f3", F.array()), F.coalesce("f5", F.array())),
                                       lambda f: f.isin(*C.QC_POOR_FLAGS) | f.startswith("preprocess_failed")).alias("qc_poor")))
    row = spark.createDataFrame([(dv, snap, info["checksum"], run_id, info["split_version"], info["preprocess_version"],
                                  info["external_source"], json.dumps(counts, sort_keys=True), info["code_commit"],
                                  now.replace(tzinfo=None))],
                                "data_version string, manifest_snapshot long, checksum string, contract_run_id string, "
                                "split_version string, preprocess_version string, external_source string, counts string, "
                                "code_commit string, created_at timestamp")
    for name, df in ((f"{gold}.stats", stats(m, dv, qc)), (f"{gold}.data_versions", row)):
        if spark.catalog.tableExists(name):
            spark.sql(f"DELETE FROM {name} WHERE data_version = '{dv}'")   # dòng dở của lần chạy chết trước khi tạo tag
            df.writeTo(name).append()
        else:
            df.writeTo(name).create()
    spark.sql(f"ALTER TABLE {MANIFEST} CREATE TAG `{dv}` AS OF VERSION {snap}")     # bước cuối
    print(json.dumps({k: info[k] for k in ("data_version", "manifest_snapshot", "checksum", "counts", "contract_run_id")},
                     ensure_ascii=False))
    spark.stop()


if __name__ == "__main__":
    main()
