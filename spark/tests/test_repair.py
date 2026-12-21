"""Test hồi quy cho quy tắc sửa dữ liệu trên các trường hợp thật đã biết (đề tài §6.12).
Cần bảng local.bronze.raw_files (spark-submit spark/jobs/bronze_local.py)."""
import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from spark.repair.run import run


@pytest.fixture(scope="module")
def spark():
    s = SparkSession.builder.appName("test-repair").getOrCreate()
    s.sparkContext.setLogLevel("ERROR")
    yield s


@pytest.fixture(scope="module")
def full(spark):
    return run(spark, write=False)


def test_no_rules_no_changes(spark):
    w, ch, report, _, _ = run(spark, rule_ids=[], write=False)
    assert ch.count() == 0 and report == []
    assert w.where("status != 'ingested'").count() == 0


def test_all_contracts_hold(full):
    _, _, report, _, _ = full
    assert len(report) == 12
    assert [r["rule_id"] for r in report if not r["ok"]] == []


def test_twins_40_41_quarantined(full):
    w = full[0]
    hit = w.where((F.col("source") == "ostrava") & F.col("patient_raw").isin("040", "041"))
    q = hit.where("exclude_reason = 'label_conflict_exact_duplicate'")
    assert q.select("sha256").distinct().count() == 19
    assert {r.patient_raw for r in q.select("patient_raw").distinct().collect()} == {"040", "041"}


def test_png_format_from_magic_bytes(full):
    w = full[0]
    s = w.where("source = 'shenzhen' AND ext = 'jpg' AND fmt = 'png'")
    assert s.count() == 536
    assert s.where("format != 'png'").count() == 0


def test_out_of_range_set_null_and_flagged(full):
    w = full[0]
    f = w.where(F.array_contains("flags", "metadata_out_of_range"))
    pts = {(r.source, r.patient_raw) for r in f.select("source", "patient_raw").distinct().collect()}
    assert {("farfum", "patient05"), ("farfum", "patient11")} <= pts and len(pts) == 4
    assert f.where("bw IS NOT NULL").count() == 0


def test_sex_taken_from_table(full):
    w = full[0]
    r = w.where("source = 'ostrava' AND patient_raw = '108' AND series = 1").select("sex").distinct().collect()
    assert [x.sex for x in r] == ["M"]


def test_labels_never_changed(full):
    _, ch, _, _, _ = full
    assert ch.where(F.col("field").isin("label_raw", "label", "unified")).count() == 0
