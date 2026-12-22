"""J10: gộp tệp nhỏ, bỏ snapshot cũ nhưng giữ tag, xóa tệp mồ côi cũ, bỏ qua compaction khi tag trỏ vào snapshot hiện hành."""
import os
import time

import pytest

from spark.jobs.j10_maintenance import parse, run

NS = "local.test_j10"


@pytest.fixture(scope="module")
def spark():
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession
    s = SparkSession.builder.getOrCreate()
    drop_ns(s)
    s.sql(f"CREATE NAMESPACE {NS}")
    yield s
    drop_ns(s)


def drop_ns(s):
    """Catalog hadoop không có DROP NAMESPACE CASCADE; thư mục còn tệp mồ côi của test nên xóa hẳn thư mục."""
    import shutil
    wh = s.conf.get("spark.sql.catalog.local.warehouse").replace("file:", "")
    shutil.rmtree(os.path.join(wh, NS.split(".", 1)[1]), ignore_errors=True)
    s.catalog.clearCache()


def table(spark, name, n=6):
    t = f"{NS}.{name}"
    spark.sql(f"DROP TABLE IF EXISTS {t} PURGE")
    spark.sql(f"CREATE TABLE {t} (id INT, v STRING) USING iceberg")
    for k in range(n):
        spark.sql(f"INSERT INTO {t} VALUES ({k}, 'x{k}')")                # mỗi lần một tệp, một snapshot
    return t


def test_compact_expire_keep_tag_and_orphans(spark):
    t = table(spark, "small")
    first = spark.sql(f"SELECT snapshot_id FROM {t}.snapshots ORDER BY committed_at LIMIT 1").collect()[0][0]
    spark.sql(f"ALTER TABLE {t} CREATE TAG `dv-test` AS OF VERSION {first}")
    data_dir = os.path.dirname(spark.sql(f"SELECT file_path FROM {t}.files LIMIT 1").collect()[0][0].replace("file:", ""))
    orphan, fresh = os.path.join(data_dir, "orphan-old.parquet"), os.path.join(data_dir, "orphan-new.parquet")
    for p in (orphan, fresh):
        with open(p, "wb") as f:
            f.write(b"x")
    old = time.time() - 5 * 86400
    os.utime(orphan, (old, old))
    args = parse(["--retain-days", "0", "--retain-last", "2", "--orphan-days", "1", "--min-input-files", "2"])
    _, rows, bad = run(spark, args, [t], out=f"{NS}.maintenance")
    r = rows[0]
    assert bad == [] and r["compaction"] == "done"
    assert r["files_before"] == 6 and r["files_after"] == 1 and r["rewritten_files"] == 6
    assert r["snapshots_before"] == 6 and r["snapshots_after"] == 3   # compaction + insert cuối + snapshot có tag
    assert r["orphan_files"] == 1 and not os.path.exists(orphan) and os.path.exists(fresh)
    assert spark.table(t).count() == 6
    assert spark.sql(f"SELECT count(*) FROM {t} VERSION AS OF 'dv-test'").collect()[0][0] == 1
    assert spark.table(f"{NS}.maintenance").count() == 1


def test_skip_compaction_when_current_is_tagged_and_dry_run(spark):
    t = table(spark, "tagged")
    cur = spark.sql(f"SELECT snapshot_id FROM {t}.snapshots ORDER BY committed_at DESC LIMIT 1").collect()[0][0]
    spark.sql(f"ALTER TABLE {t} CREATE TAG `dv-cur` AS OF VERSION {cur}")
    _, rows, _ = run(spark, parse(["--min-input-files", "2"]), [t], out=f"{NS}.maintenance2")
    assert rows[0]["compaction"] == "skipped_tagged_current" and rows[0]["files_after"] == 6
    spark.sql(f"INSERT INTO {t} VALUES (99, 'y')")
    spark.sql(f"CALL local.system.rollback_to_snapshot('{t[len('local.'):]}', {cur})")   # snapshot mới nhất ≠ hiện hành
    _, rows, _ = run(spark, parse(["--min-input-files", "2"]), [t], out=f"{NS}.maintenance2")
    assert rows[0]["compaction"] == "skipped_tagged_current"
    from spark.jobs.j10_maintenance import maintain
    t3 = table(spark, "manifest_like")
    rec, _ = maintain(spark, t3, parse(["--min-input-files", "2"]), no_compact={t3})
    assert rec["compaction"] == "skipped_manifest" and rec["files_after"] == 6
    t2 = table(spark, "dry")
    data_dir = os.path.dirname(spark.sql(f"SELECT file_path FROM {t2}.files LIMIT 1").collect()[0][0].replace("file:", ""))
    orphan = os.path.join(data_dir, "orphan-old.parquet")
    with open(orphan, "wb") as f:
        f.write(b"x")
    old = time.time() - 5 * 86400
    os.utime(orphan, (old, old))
    _, rows, _ = run(spark, parse(["--dry-run", "--retain-days", "0", "--retain-last", "1"]), [t2], out=f"{NS}.maintenance3")
    assert rows[0]["files_after"] == 6 and rows[0]["snapshots_after"] == 6
    assert rows[0]["orphan_files"] == 1 and os.path.exists(orphan)              # dry-run: đếm, không xóa
    assert not spark.catalog.tableExists(f"{NS}.maintenance3")


def test_parse_rejects_unsafe():
    for bad in (["--retain-last", "0"], ["--orphan-days", "0"], ["--retain-days", "-1"]):
        with pytest.raises(SystemExit):
            parse(bad)
