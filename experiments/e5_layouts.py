"""E5, bản cục bộ: cách lưu bảng ảnh ảnh hưởng tới byte phải đọc và thời gian truy vấn (đề tài §7.1, O1).

    docker compose -f docker/compose.yaml run --rm --no-deps spark python3 -m experiments.e5_layouts     # → work/e5/<cỡ>x.json, khoảng 15 phút

Cùng các dòng và cột (từ `bronze.images`, làm phẳng vì CSV không chứa được cột lồng), bảy cách lưu:
- `csv`, `csv_gz` (nén gzip), `parquet`: một thư mục, không phân vùng.
- `iceberg`: không phân vùng, để tách phần do phân vùng khỏi phần do định dạng.
- `iceberg_nguon`: phân vùng theo `source` như thiết kế.
- `iceberg_vun`: như trên nhưng ghi thành nhiều lần nối nhỏ, giống job đồng bộ mỗi giờ khi chưa gộp tệp.
- `iceberg_gop`: bảng vụn sau `rewrite_data_files`.

Hai số đo byte:
- `needed`: tính từ chân tệp Parquet: các cột cần dùng ở những nhóm dòng mà min/max không loại được, cộng chân của các tệp phải mở. Không phụ thuộc máy hay bộ đọc.
  Không gồm metadata của Iceberg. Bộ đọc lọc được theo trang thì có thể đọc ít hơn số này. CSV luôn là cả tệp.
- `bytes`: byte Spark thật sự đọc (bộ đếm Hadoop FileSystem của cả tiến trình), gồm metadata và phần đọc dư theo khối, khoảng 0,1 MB mỗi tệp mở ra.
Athena tính tiền theo byte nó quét; số đó chưa đo ở đây. Bảng dựng trong thư mục tạm của container; kho thật chỉ được đọc.
Dữ liệu nhân bản (cỡ > 1) có `_id` băm lại, chỉ dùng để đo.
"""
import json
import os
import shutil
import statistics
import sys
import time

BASE, OUT = "/tmp/e5", "work/e5"
COMMITS, REPEATS, WARMUP = 100, 6, 2                              # số lần đo chẵn để hai chiều chạy bằng nhau
PRICE_TB, MIN_BYTES = 5.0, 10 * 10**6                              # giá Athena: USD mỗi TB, tối thiểu 10 MB mỗi truy vấn
LAYOUTS = ("csv", "csv_gz", "parquet", "iceberg", "iceberg_nguon", "iceberg_vun", "iceberg_gop")


def queries(one_id):
    """{tên: (SQL, cột phải đọc hoặc None là mọi cột, (cột lọc, giá trị) hoặc None)}"""
    return {"đếm theo nguồn và nhãn, cả bảng": ("SELECT source, rop_binary, count(*) n FROM t GROUP BY ALL", {"source", "rop_binary"}, None),
            "chất lượng ảnh theo máy, một nguồn": ("SELECT device, count(*) n, round(avg(brightness), 6) b FROM t WHERE source = 'shenzhen' GROUP BY ALL",
                                                    {"source", "device", "brightness"}, ("source", "shenzhen")),
            "mọi cột của một nguồn": ("SELECT * FROM t WHERE source = 'hvdropdb'", None, ("source", "hvdropdb")),
            "tìm một ảnh theo mã": (f"SELECT * FROM t WHERE image_id = '{one_id}'", None, ("image_id", one_id))}


def needed(files, columns, where, every_footer):
    """Byte phải đọc từ các tệp Parquet khi chỉ bỏ được cả cột và cả nhóm dòng. `every_footer`: phải mở chân mọi tệp (Parquet thường); Iceberg loại tệp từ manifest trước khi mở."""
    import pyarrow.parquet as pq
    total = 0
    for path in files:
        m, hit = pq.ParquetFile(path).metadata, False
        for g in range(m.num_row_groups):
            cols = {m.row_group(g).column(c).path_in_schema: m.row_group(g).column(c) for c in range(m.num_columns)}
            st = cols[where[0]].statistics if where else None
            if st is not None and st.has_min_max and not st.min <= where[1] <= st.max:
                continue
            hit = True
            total += sum(c.total_compressed_size for k, c in cols.items() if columns is None or k in columns)
        if hit or every_footer:
            total += m.serialized_size
    return total


def cost(scanned):
    """USD cho một triệu truy vấn Athena đọc chừng này byte."""
    return max(scanned, MIN_BYTES) / 10**12 * PRICE_TB * 10**6


def signature(rows):
    return sorted(repr(tuple(r)) for r in rows)


def session():
    from pyspark.sql import SparkSession
    spark = (SparkSession.builder.master("local[4]").config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "8")
             .config("spark.sql.catalog.e5", "org.apache.iceberg.spark.SparkCatalog").config("spark.sql.catalog.e5.type", "hadoop")
             .config("spark.sql.catalog.e5.warehouse", f"{BASE}/kho").config("spark.sql.catalog.e5.cache-enabled", "false").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def rows(spark, scale):
    from pyspark.sql import functions as F
    d = spark.table("local.bronze.images")
    s = d.select(F.col("_id").alias("old"), "source", "source_path", "org_id", "case_id", "patient_key", "eye", "device", "width", "height", "bytes", "format",
                 F.col("labels.unified.rop_binary").alias("rop_binary"), F.col("labels.unified.rop_stage").alias("rop_stage"),
                 F.col("labels.unified.plus_status").alias("plus_status"), F.col("qc.brightness").alias("brightness"), F.col("qc.blur_lapvar").alias("blur"),
                 "status", "updated_at")
    s = s.crossJoin(F.broadcast(spark.range(scale).withColumnRenamed("id", "copy")))
    s = s.withColumn("image_id", F.when(F.col("copy") == 0, F.col("old")).otherwise(F.sha2(F.concat_ws(":", "old", "copy"), 256)))
    uri = [F.concat(F.lit(f"s3://lake/objects/{k}/"), "image_id", F.lit(e)).alias(f"{k}_uri") for k, e in (("bronze", ".jpg"), ("thumbs", ".webp"))]
    return s.select("image_id", *[c for c in s.columns if c not in ("old", "copy", "image_id")], *uri)


def bytes_read(spark):
    return sum(s.getBytesRead() for s in spark.sparkContext._jvm.org.apache.hadoop.fs.FileSystem.getAllStatistics())


def build(spark, scale):
    """Dựng bảy bảng, trả {cách lưu: hàm mở bảng thành view t}."""
    from pyspark.sql import functions as F
    df = rows(spark, scale).repartition(max(1, scale // 10)).cache()
    df.count()
    df.write.option("header", True).csv(f"{BASE}/csv")
    df.write.option("header", True).option("compression", "gzip").csv(f"{BASE}/csv_gz")
    df.write.option("compression", "zstd").parquet(f"{BASE}/parquet")        # Iceberg mặc định zstd; để cùng kiểu nén
    spark.conf.set("spark.sql.iceberg.compression-codec", "zstd")
    spark.sql("CREATE NAMESPACE IF NOT EXISTS e5.k")
    df.writeTo("e5.k.iceberg").create()
    df.sortWithinPartitions("source").writeTo("e5.k.iceberg_nguon").partitionedBy(F.col("source")).create()
    part = df.withColumn("lan", F.pmod(F.xxhash64("image_id"), F.lit(COMMITS))).repartition(COMMITS, "lan").cache()
    for name in ("iceberg_vun", "iceberg_gop"):
        df.limit(0).writeTo(f"e5.k.{name}").partitionedBy(F.col("source")).create()
        for i in range(COMMITS):
            part.where(F.col("lan") == i).drop("lan").coalesce(1).sortWithinPartitions("source").writeTo(f"e5.k.{name}").append()
    t = time.perf_counter()
    before = bytes_read(spark)
    spark.sql("CALL e5.system.rewrite_data_files(table => 'k.iceberg_gop')").collect()
    compaction = {"seconds": time.perf_counter() - t, "bytes_read": bytes_read(spark) - before}
    ids = df.where("source = 'rop_vl'").select("image_id").orderBy("image_id")
    one_id = ids.limit(ids.count() // 2).agg(F.max("image_id")).collect()[0][0]            # mã ở giữa: mã ở đầu bảng thì min/max loại gần hết tệp
    schema, n = df.schema, df.count()
    part.unpersist()
    df.unpersist()
    opens = {k: lambda k=k: spark.read.schema(schema).option("header", True).csv(f"{BASE}/{k}") for k in ("csv", "csv_gz")}
    opens["parquet"] = lambda: spark.read.schema(schema).parquet(f"{BASE}/parquet")
    opens.update({k: lambda k=k: spark.table(f"e5.k.{k}") for k in LAYOUTS if k.startswith("iceberg")})
    return opens, one_id, n, compaction


def data_files(spark, name):
    """Tệp dữ liệu của bảng ở snapshot hiện hành."""
    if name.startswith("iceberg"):
        return [r[0].removeprefix("file:") for r in spark.sql(f"SELECT file_path FROM e5.k.{name}.files").collect()]
    return [os.path.join(BASE, name, x) for x in os.listdir(f"{BASE}/{name}") if x.startswith("part-")]


def size(files, name):
    meta = sum(os.path.getsize(os.path.join(d, x)) for d, _, fs in os.walk(f"{BASE}/kho/k/{name}/metadata") for x in fs if not x.endswith(".crc"))
    return {"files": len(files), "bytes": sum(map(os.path.getsize, files)), "metadata_bytes": meta}


def clean_metadata(spark, name):
    """Dung lượng metadata sau từng bước dọn. Chạy sau khi đo truy vấn vì nó đổi bảng."""
    out = {"before": size([], name)["metadata_bytes"]}
    spark.sql(f"CALL e5.system.expire_snapshots(table => 'k.{name}', older_than => TIMESTAMP '2100-01-01 00:00:00', retain_last => 1)").collect()
    out["snapshots_expired"] = size([], name)["metadata_bytes"]
    spark.sql(f"ALTER TABLE e5.k.{name} SET TBLPROPERTIES ('write.metadata.delete-after-commit.enabled'='true', 'write.metadata.previous-versions-max'='1')")
    out["old_versions_deleted"] = size([], name)["metadata_bytes"]
    return out


def measure(spark, opens, qs):
    """Mỗi vòng đi qua mọi cách lưu, để máy chậm dần không đổ hết vào một cách. Kết quả khác nhau giữa các cách lưu thì dừng."""
    secs, scanned, answer = {}, {}, {}
    for r in range(WARMUP + REPEATS):
        for name in LAYOUTS if r % 2 else reversed(LAYOUTS):
            for q, (sql, *_) in qs.items():
                b, t = bytes_read(spark), time.perf_counter()
                opens[name]().createOrReplaceTempView("t")
                got = spark.sql(sql).collect()
                dt, db = time.perf_counter() - t, bytes_read(spark) - b
                if answer.setdefault(q, signature(got)) != signature(got):
                    raise SystemExit(f"{name}: '{q}' cho kết quả khác các cách lưu kia")
                if not got:
                    raise SystemExit(f"'{q}' không ra dòng nào")
                if r >= WARMUP:
                    secs.setdefault((name, q), []).append(dt)
                    scanned.setdefault((name, q), []).append(db)
    return {name: {q: {"median_s": statistics.median(secs[name, q]), "min_s": min(secs[name, q]), "max_s": max(secs[name, q]),
                       "bytes": statistics.median(scanned[name, q]), "bytes_spread": max(scanned[name, q]) - min(scanned[name, q])} for q in qs} for name in LAYOUTS}


def main(scales):
    os.makedirs(OUT, exist_ok=True)
    for scale in scales:
        shutil.rmtree(BASE, ignore_errors=True)
        t0, spark = time.perf_counter(), session()
        opens, one_id, n, compaction = build(spark, scale)
        t1 = time.perf_counter()
        files, qs = {k: data_files(spark, k) for k in LAYOUTS}, queries(one_id)
        sizes = {k: size(files[k], k) for k in LAYOUTS}
        out = {"scale": scale, "rows": n, "commits": COMMITS, "repeats": REPEATS, "sizes": sizes, "compaction": compaction,
               "queries": measure(spark, opens, qs), "build_s": t1 - t0, "measure_s": time.perf_counter() - t1}
        for k in LAYOUTS:
            for q, (_, columns, where) in qs.items():
                n_bytes = sizes[k]["bytes"] if k.startswith("csv") else needed(files[k], columns, where, k == "parquet")
                out["queries"][k][q].update(needed=n_bytes, usd_per_million=cost(n_bytes))
        out["metadata_cleanup"] = clean_metadata(spark, "iceberg_gop")
        with open(f"{OUT}/{scale}x.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"{scale}x: {n} dòng, dựng {out['build_s']:.0f} s, đo {out['measure_s']:.0f} s, gộp tệp {compaction['seconds']:.1f} s")
        for k in LAYOUTS:
            s = sizes[k]
            print(f"  {k:14} {s['files']:4} tệp {s['bytes'] / 1e6:7.2f} MB, metadata {s['metadata_bytes'] / 1e6:5.2f} MB |",
                  " | ".join(f"{v['needed'] / 1e6:.3f} / {v['bytes'] / 1e6:.3f} MB {v['median_s']:.2f} s" for v in out["queries"][k].values()), flush=True)
        print("  metadata khi dọn (MB):", {k: round(v / 1e6, 2) for k, v in out["metadata_cleanup"].items()}, flush=True)
        shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [1, 100])
