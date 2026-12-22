"""J7: mỗi contract bắt được vi phạm của nó; cả job thoát mã 1 khi manifest bị phá. Cần Spark (chạy trong container),
khoảng 5 phút; test cả job chạy J7 thật trên bản sao manifest."""
import os
import subprocess
import sys

import pytest

pytest.importorskip("pyspark")
from pyspark.sql import SparkSession, functions as F  # noqa: E402

from spark.contracts import checks as C  # noqa: E402
from spark.jobs.j7_contracts import run_checks  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COLS = "image_id string, split string, source string, split_group string, patient_key string, rop_binary int, " \
       "split_version string, preprocess_version string, external_source string, split_seed int, silver_uri string, silver_sha256 string"


@pytest.fixture(scope="module")
def spark():
    return SparkSession.builder.getOrCreate()


def good_rows():
    rows = []
    for i in range(100):                                       # 70/15/15, mỗi nhóm 1 bệnh nhân 1 ảnh, dương ~30% mỗi split
        split, j, n = ("train", i, 70) if i < 70 else ("val", i - 70, 15) if i < 85 else ("test", i - 85, 15)
        pos = int(j < int(0.3 * n))
        rows.append((f"i{i:03d}", split, "ostrava", f"g{i}", f"ostrava:{i}", pos, "sp-t", "pv-t", "shenzhen", 1, f"u{i}", f"h{i}"))
    for i in range(10):
        rows.append((f"e{i:03d}", "test_external", "shenzhen", f"x{i}", f"shenzhen:{i}", 1, "sp-t", "pv-t", "shenzhen", 1, f"v{i}", f"k{i}"))
    return rows


def run(spark, rows, dedup=(), repaired=(), qc_flags=None):
    m = spark.createDataFrame(rows, COLS)
    ids = [r[0] for r in rows]
    d = spark.createDataFrame(list(dedup) or [("none", None)], "_id string, dup_group string")
    rp = spark.createDataFrame(list(repaired) or [("none", "k", "x", None)],
                               "sha256 string, group_key string, source string, patient_raw string")
    qc = spark.createDataFrame([(i, (qc_flags or {}).get(i, [])) for i in ids], "_id string, flags array<string>")
    pre = spark.createDataFrame([(i, []) for i in ids], "_id string, flags array<string>")
    import spark.jobs.j7_contracts as j7
    orig = j7.file_ok
    j7.file_ok = lambda lake: (lambda u, h: not str(u).startswith("missing"))
    try:
        res = run_checks(m, d, rp, qc, pre, lake="/nonexistent", fractions={"train": 0.7, "val": 0.15, "test": 0.15})
    finally:
        j7.file_ok = orig
    return {r["check"]: r["passed"] for r in res}


def failed(res):
    return sorted(k for k, v in res.items() if not v)


def test_good_passes(spark):
    assert failed(run(spark, good_rows())) == []


def mutate(rows, idx, **kw):
    cols = [c.split()[0] for c in COLS.split(", ")]
    r = list(rows[idx])
    for k, v in kw.items():
        r[cols.index(k)] = v
    rows = list(rows)
    rows[idx] = tuple(r)
    return rows


@pytest.mark.parametrize("change,expect", [
    (lambda r: r + [r[0]], "C01_unique_image_id"),
    (lambda r: mutate(r, 80, split_group="g0"), "C02_no_split_group_leak"),
    (lambda r: mutate(r, 80, patient_key="ostrava:0"), "C03_no_patient_leak"),
    (lambda r: mutate(r, 80, source="shenzhen"), "C06_external_isolated"),
    (lambda r: mutate(r, 0, rop_binary=None), "C07_all_rop_binary"),
    (lambda r: mutate(r, 0, split="holdout"), "C08_known_splits"),
    (lambda r: mutate(r, 0, preprocess_version="pv-x"), "C09_single_versions"),
    (lambda r: mutate(r, 5, silver_uri="missing.png"), "C13_silver_files"),
])
def test_each_contract_catches_its_violation(spark, change, expect):
    assert expect in failed(run(spark, change(good_rows())))


def test_dup_group_repair_key_qc_balance_sizes(spark):
    rows = good_rows()
    assert failed(run(spark, rows, dedup=[("i000", "dg_a"), ("i080", "dg_a")])) == ["C04_no_dup_group_leak"]
    assert failed(run(spark, rows, repaired=[("i000", "ostrava:twin:0+80", "ostrava", "0"),
                                             ("i080", "ostrava:twin:0+80", "ostrava", "80")])) == ["C05_no_repair_key_leak"]
    # ảnh không khớp sha256 với bảng sửa (bản có chữ in đè) vẫn nhận khóa sinh đôi qua patient_key
    assert failed(run(spark, rows, repaired=[("i000", "ostrava:twin:0+80", "ostrava", "0"),
                                             ("other_sha", "ostrava:twin:0+80", "ostrava", "80")])) == ["C05_no_repair_key_leak"]
    assert "C10_qc_poor_rate" in failed(run(spark, rows, qc_flags={f"i{i:03d}": ["decode_failed"] for i in range(70, 75)}))
    pos_val = rows
    for i in range(70, 85):                                    # val toàn dương tính
        pos_val = mutate(pos_val, i, rop_binary=1)
    assert "C11_label_balance" in failed(run(spark, pos_val))
    shrunk = [r for r in rows if not (r[1] == "val" and int(r[0][1:]) < 80)]
    assert "C12_split_sizes" in failed(run(spark, shrunk))


def test_shard_count(spark):
    m = spark.createDataFrame(good_rows(), COLS)
    ok = spark.createDataFrame([("train", 70), ("val", 15), ("test", 15), ("test_external", 10)], "split string, n long")
    assert C.shard_count(m, ok)["passed"]
    bad = spark.createDataFrame([("train", 69), ("val", 15), ("test", 15), ("test_external", 10)], "split string, n long")
    assert not C.shard_count(m, bad)["passed"]


def test_job_stops_on_broken_manifest(spark):
    """Cả job: bản sao manifest thật bị phá (một bệnh nhân ở hai split) → thoát mã 1, ghi kết quả SAI."""
    if not spark.catalog.tableExists("local.gold.manifest"):
        pytest.skip("chưa chạy J6")
    spark.sql("CREATE NAMESPACE IF NOT EXISTS local.test_j7")
    m = spark.table("local.gold.manifest")
    victim = m.where("split = 'val' AND patient_key IS NOT NULL").select("patient_key").first()[0]
    train_pk = m.where("split = 'train' AND patient_key IS NOT NULL").select("patient_key").first()[0]
    broken = m.withColumn("patient_key", F.when(F.col("patient_key") == victim, F.lit(train_pk)).otherwise(F.col("patient_key")))
    broken.writeTo("local.test_j7.manifest").createOrReplace()
    spark.sql("DROP TABLE IF EXISTS local.test_j7.results")
    env = {**os.environ, "MANIFEST_TABLE": "local.test_j7.manifest", "DQ_TABLE": "local.test_j7.results"}
    try:
        p = subprocess.run([sys.executable, "spark/jobs/j7_contracts.py"], cwd=ROOT, env=env, capture_output=True, text=True)
        assert p.returncode == 1, p.stdout[-2000:] + p.stderr[-2000:]
        r = spark.table("local.test_j7.results")
        # đổi patient_key: C03 bắt theo bệnh nhân, C05 bắt theo khóa sau sửa dữ liệu nối qua patient_key
        assert sorted(x.check for x in r.where("NOT passed").collect()) == ["C03_no_patient_leak", "C05_no_repair_key_leak"]
    finally:
        spark.sql("DROP TABLE IF EXISTS local.test_j7.results")
        spark.sql("DROP TABLE IF EXISTS local.test_j7.manifest")
        spark.sql("DROP NAMESPACE IF EXISTS local.test_j7")
