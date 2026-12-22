"""J10: bảo trì bảng Iceberg hằng tuần (đề tài §6.5, bảng job): compaction, expire snapshots, xóa tệp mồ côi.

Với mỗi bảng trong catalog (hoặc các bảng chỉ định bằng --tables):
1. `rewrite_data_files` (binpack): gộp tệp nhỏ khi một nhóm có từ `--min-input-files` tệp. **Không compaction
   `gold.manifest`** (NO_COMPACT) và bảng có tag trỏ vào snapshot hiện hành (nhánh `main`): compaction tạo snapshot mới,
   cổng J7 của J8 gắn với snapshot nên phải chạy lại J7, có thể sinh thêm một tag `dv-` cùng checksum.
2. `expire_snapshots`: bỏ snapshot cũ hơn `--retain-days` ngày, luôn giữ `--retain-last` snapshot mới nhất. Snapshot có
   tag (`dv-…`) được Iceberg giữ lại, nên mọi `data_version` vẫn đọc được. Snapshot không có tag (ghi trong
   `ops.pipeline_runs.output_snapshot`, `dq.results.manifest_snapshot`) sau 7 ngày không còn đọc lại được.
3. `remove_orphan_files`: xóa tệp trong thư mục bảng mà không metadata nào tham chiếu, chỉ tệp cũ hơn `--orphan-days`
   ngày (tệp mới hơn có thể là của một lần ghi đang chạy).
Sau cùng đọc lại từng tag (`VERSION AS OF`); tag nào không đọc được → thoát mã 1. Mỗi bảng ghi một dòng vào
`<catalog>.ops.maintenance` (trước/sau: số tệp, số byte, số snapshot; số tệp gộp, số snapshot bỏ, số tệp mồ côi).
`--dry-run`: chỉ liệt kê tệp mồ côi và đếm, không ghi gì vào bảng nào.
Không chạy J10 cùng lúc với `build_data_version`: Iceberg thử lại khi commit xung đột, nhưng catalog hadoop trên ổ cục bộ
dựa vào rename, không an toàn tuyệt đối khi ghi đồng thời. Mốc thời gian ghi kèm `+00:00` nên không phụ thuộc múi giờ
của phiên Spark.
    spark-submit spark/jobs/j10_maintenance.py [--retain-days 7] [--retain-last 5] [--orphan-days 3] [--dry-run]
"""
import argparse
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

from pyspark.sql import SparkSession, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

CATALOG = os.environ.get("ROP_CATALOG", "local")
OUT = os.environ.get("MAINTENANCE_TABLE", f"{CATALOG}.ops.maintenance")
NO_COMPACT = {f"{CATALOG}.gold.manifest"}
ROW = T.StructType([T.StructField(n, t) for n, t in [
    ("run_id", T.StringType()), ("table", T.StringType()), ("dry_run", T.BooleanType()),
    ("files_before", T.LongType()), ("files_after", T.LongType()), ("bytes_before", T.LongType()), ("bytes_after", T.LongType()),
    ("snapshots_before", T.LongType()), ("snapshots_after", T.LongType()), ("tags", T.LongType()),
    ("compaction", T.StringType()), ("rewritten_files", T.LongType()), ("added_files", T.LongType()),
    ("expired_data_files", T.LongType()), ("expired_manifest_lists", T.LongType()), ("orphan_files", T.LongType()),
    ("seconds", T.DoubleType()), ("finished_at", T.TimestampType())]])


def all_tables(spark, catalog=CATALOG):
    out = []
    for ns in [r[0] for r in spark.sql(f"SHOW NAMESPACES IN {catalog}").collect()]:
        out += [f"{catalog}.{ns}.{r.tableName}" for r in spark.sql(f"SHOW TABLES IN {catalog}.{ns}").collect()]
    return sorted(out)


def stats(spark, t):
    f = spark.sql(f"SELECT count(*) n, coalesce(sum(file_size_in_bytes), 0) b FROM {t}.files").collect()[0]
    snaps = spark.table(f"{t}.snapshots").count()
    tags = spark.sql(f"SELECT name, snapshot_id FROM {t}.refs WHERE type = 'TAG'").collect()
    return {"files": f.n, "bytes": f.b, "snapshots": snaps, "tags": {r.name: r.snapshot_id for r in tags}}


def current_snapshot(spark, t):
    """Snapshot hiện hành = đầu nhánh `main` (đúng cả sau rollback, khi snapshot mới nhất không phải hiện hành)."""
    r = spark.sql(f"SELECT snapshot_id FROM {t}.refs WHERE name = 'main'").collect()
    return r[0].snapshot_id if r else None


def ts(dt):
    return f"TIMESTAMP '{dt.strftime('%Y-%m-%d %H:%M:%S')}+00:00'"


def short(catalog, t):
    return t[len(catalog) + 1:]


def maintain(spark, t, args, catalog=CATALOG, now=None, no_compact=NO_COMPACT):
    now = now or datetime.now(timezone.utc)
    t0 = datetime.now(timezone.utc)
    b = stats(spark, t)
    name = short(catalog, t)
    rec = {"table": t, "dry_run": args.dry_run, "files_before": b["files"], "bytes_before": b["bytes"],
           "snapshots_before": b["snapshots"], "tags": len(b["tags"]), "rewritten_files": 0, "added_files": 0,
           "expired_data_files": 0, "expired_manifest_lists": 0}
    cur = current_snapshot(spark, t)
    if args.dry_run:
        rec["compaction"] = "dry_run"
    elif t in no_compact:
        rec["compaction"] = "skipped_manifest"
    elif cur is not None and cur in b["tags"].values():
        rec["compaction"] = "skipped_tagged_current"
    else:
        r = spark.sql(f"CALL {catalog}.system.rewrite_data_files(table => '{name}', "
                      f"options => map('min-input-files', '{args.min_input_files}'))").collect()[0]
        rec.update(compaction="done", rewritten_files=r.rewritten_data_files_count, added_files=r.added_data_files_count)
    if not args.dry_run:
        r = spark.sql(f"CALL {catalog}.system.expire_snapshots(table => '{name}', "
                      f"older_than => {ts(now - timedelta(days=args.retain_days))}, "
                      f"retain_last => {args.retain_last})").collect()[0]
        rec.update(expired_data_files=r.deleted_data_files_count, expired_manifest_lists=r.deleted_manifest_lists_count)
    rec["orphan_files"] = len(spark.sql(f"CALL {catalog}.system.remove_orphan_files(table => '{name}', "
                                        f"older_than => {ts(now - timedelta(days=args.orphan_days))}, "
                                        f"dry_run => {str(args.dry_run).lower()})")
                              .collect())
    a = stats(spark, t)
    rec["lost_tags"] = [g for g in b["tags"] if g not in a["tags"]]
    rec.update(files_after=a["files"], bytes_after=a["bytes"], snapshots_after=a["snapshots"],
               seconds=(datetime.now(timezone.utc) - t0).total_seconds(), finished_at=datetime.now(timezone.utc))
    return rec, a["tags"]


def check_tags(spark, t, tags):
    """Đọc lại từng tag; trả về các tag không đọc được."""
    bad = []
    for g in tags:
        try:
            spark.sql(f"SELECT count(*) FROM {t} VERSION AS OF '{g}'").collect()
        except Exception as e:                                       # noqa: BLE001
            bad.append(f"{g}: {type(e).__name__}")
    return bad


def run(spark, args, tables, catalog=CATALOG, out=OUT):
    run_id = uuid.uuid4().hex[:12]
    rows, bad = [], []
    for t in tables:
        if t == out:
            continue                                                 # bảng nhật ký của chính J10, ghi ở cuối
        rec, tags = maintain(spark, t, args, catalog)
        bad += [f"{t} {g}: mất tag" for g in rec.pop("lost_tags")] + [f"{t} {x}" for x in check_tags(spark, t, tags)]
        rows.append({"run_id": run_id, **rec})
        print(f"{t:38s} tệp {rec['files_before']:4d} → {rec['files_after']:4d}  snapshot {rec['snapshots_before']:3d} → "
              f"{rec['snapshots_after']:3d}  tag {rec['tags']}  compaction {rec['compaction']}  mồ côi {rec['orphan_files']}")
    if not args.dry_run and rows:
        df = spark.createDataFrame([tuple(r[f.name] for f in ROW.fields) for r in rows], ROW)
        if spark.catalog.tableExists(out):
            df.writeTo(out).append()
        else:
            df.writeTo(out).using("iceberg").create()
    return run_id, rows, bad


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--tables", nargs="*", help="mặc định: mọi bảng trong catalog")
    p.add_argument("--retain-days", type=float, default=7)
    p.add_argument("--retain-last", type=int, default=5)
    p.add_argument("--orphan-days", type=float, default=3)
    p.add_argument("--min-input-files", type=int, default=5)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    if a.retain_last < 1 or a.orphan_days < 1 or a.retain_days < 0:
        p.error("--retain-last ≥ 1, --orphan-days ≥ 1 (tệp mới hơn có thể đang được ghi), --retain-days ≥ 0")
    return a


def main():
    args = parse()
    spark = SparkSession.builder.appName("j10-maintenance").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    tables = args.tables or all_tables(spark)
    run_id, rows, bad = run(spark, args, tables)
    tf = sum(r["files_before"] for r in rows), sum(r["files_after"] for r in rows)
    print(f"J10 {run_id}: {len(rows)} bảng, tệp dữ liệu {tf[0]} → {tf[1]}, "
          f"snapshot {sum(r['snapshots_before'] for r in rows)} → {sum(r['snapshots_after'] for r in rows)} "
          f"(compaction thêm {sum(1 for r in rows if r['rewritten_files'])}), "
          f"tệp mồ côi {sum(r['orphan_files'] for r in rows)}{' (dry-run)' if args.dry_run else ''}")
    spark.stop()
    if bad:
        raise SystemExit("tag không đọc được: " + "; ".join(bad))


if __name__ == "__main__":
    main()
