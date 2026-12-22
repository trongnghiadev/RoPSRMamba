"""J8: chặn khi J7 chưa đạt, không tạo tag trùng, dựng lại shard cho cùng SHA256 (E6)."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_next_tag_and_checksum():
    pytest.importorskip("pyspark")
    from spark.jobs.j8_shard_tag import checksum, next_tag
    assert next_tag({}, "20261222") == "dv-20261222-1"
    assert next_tag({"dv-20261222-1": 1, "dv-20261222-3": 2, "dv-20261221-9": 3, "other": 4}, "20261222") == "dv-20261222-4"
    a = [{"split": "train", "shard": 1, "sha256": "b"}, {"split": "train", "shard": 0, "sha256": "a"}]
    assert checksum(a) == checksum(list(reversed(a)))
    assert checksum(a) != checksum([{"split": "train", "shard": 0, "sha256": "b"}, {"split": "train", "shard": 1, "sha256": "a"}])


@pytest.fixture(scope="module")
def spark():
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession
    s = SparkSession.builder.getOrCreate()
    if not s.catalog.tableExists("local.gold.data_versions"):
        pytest.skip("chưa chạy J8")
    return s


def run_job(env):
    return subprocess.run([sys.executable, "spark/jobs/j8_shard_tag.py"], cwd=ROOT, env={**os.environ, **env},
                          capture_output=True, text=True)


def test_blocked_without_passing_contracts(spark):
    """DQ_TABLE trỏ tới bảng có lần J7 sai trên snapshot hiện hành → thoát mã 1, không thêm tag."""
    from pyspark.sql import functions as F
    from spark.jobs.j8_shard_tag import current_snapshot
    snap = current_snapshot(spark, "local.gold.manifest")
    tags_before = spark.sql("SELECT count(*) FROM local.gold.manifest.refs WHERE type = 'TAG'").first()[0]
    spark.sql("CREATE NAMESPACE IF NOT EXISTS local.test_j8")
    try:
        spark.createDataFrame([("r_fail", "C03_no_patient_leak", False, snap)],
                              "run_id string, check string, passed boolean, manifest_snapshot long") \
             .withColumn("checked_at", F.current_timestamp()) \
             .writeTo("local.test_j8.results").createOrReplace()
        p = run_job({"DQ_TABLE": "local.test_j8.results"})
        assert p.returncode == 1 and "DỪNG" in p.stdout, p.stdout[-1500:] + p.stderr[-1500:]
    finally:
        spark.sql("DROP TABLE IF EXISTS local.test_j8.results")
        spark.sql("DROP NAMESPACE IF EXISTS local.test_j8")
    assert spark.sql("SELECT count(*) FROM local.gold.manifest.refs WHERE type = 'TAG'").first()[0] == tags_before


def test_rerun_does_not_duplicate_tag(spark):
    """Chỉ chạy khi snapshot hiện hành đã có tag: nếu chưa, chạy job thật sẽ tạo phiên bản thật."""
    from spark.jobs.j8_shard_tag import current_snapshot
    snap = current_snapshot(spark, "local.gold.manifest")
    if spark.sql(f"SELECT count(*) FROM local.gold.manifest.refs WHERE type = 'TAG' AND snapshot_id = {snap} "
                 "AND name LIKE 'dv-%'").first()[0] == 0:
        pytest.skip("snapshot hiện hành chưa có tag")
    n = spark.table("local.gold.data_versions").count()
    p = run_job({})
    assert p.returncode == 0 and "đã có tag" in p.stdout, p.stdout[-1500:]
    assert spark.table("local.gold.data_versions").count() == n


def test_rebuild_val_shards_same_sha256(spark, tmp_path):
    """E6: dựng lại shard split val từ snapshot đã tag → từng shard cùng SHA256 với manifest.json của data_version."""
    from pyspark.sql import functions as F
    from spark.jobs.j8_shard_tag import LAKE, write_shards
    dv = spark.table("local.gold.data_versions").orderBy(F.desc("created_at")).first()
    info = json.load(open(os.path.join(LAKE, "shards", dv.data_version, "manifest.json"), encoding="utf-8"))
    m = spark.read.option("tag", dv.data_version).table("local.gold.manifest").where("split = 'val'")
    got = {(r["split"], r["shard"]): (r["sha256"], r["n"]) for r in write_shards(m, LAKE, str(tmp_path)).collect()}
    want = {(s["split"], s["shard"]): (s["sha256"], s["n"]) for s in info["shards"] if s["split"] == "val"}
    assert got == want and len(want) >= 1


def test_sample_json_types(spark):
    """Nhãn trong JSON mẫu là số nguyên (không 2.0), null giữ null."""
    import tarfile
    from pyspark.sql import functions as F
    from spark.jobs.j8_shard_tag import LAKE
    dv = spark.table("local.gold.data_versions").orderBy(F.desc("created_at")).first().data_version
    info = json.load(open(os.path.join(LAKE, "shards", dv, "manifest.json"), encoding="utf-8"))
    total = {}
    for s in info["shards"]:
        total[s["split"]] = total.get(s["split"], 0) + s["n"]
    sizes = [s["n"] for s in info["shards"] if total[s["split"]] >= 500]   # split < 500 ảnh chỉ có một shard nhỏ
    for s in info["shards"]:
        if s["split"] != "train" or s["shard"] != 0:
            continue
        with tarfile.open(os.path.join(LAKE, s["uri"])) as t:
            metas = [json.loads(t.extractfile(x).read()) for x in t if x.name.endswith(".json")]
        assert all(type(x["rop_binary"]) is int for x in metas)
        assert all(x["rop_stage"] is None or type(x["rop_stage"]) is int for x in metas)
    assert max(sizes) <= 1500 and min(sizes) >= 500                      # chia đều, không có shard đuôi rất nhỏ
