"""build_data_version: thứ tự bước, trạng thái của step.py, dừng chuỗi khi job tự dừng, ghi ops.pipeline_runs."""
import importlib.util
import os
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from spark.pipeline.steps import STAGES, STEPS, ordered  # noqa: E402


def test_order_and_retry_policy():
    flat = ordered()
    assert flat == [s for st in STAGES for s in st] and set(flat) == set(STEPS)
    for a, b in [("j1", "j2"), ("j2", "j3"), ("j4", "j5"), ("j5", "j6"), ("j6", "j7"), ("j7", "j8"), ("repair", "j6")]:
        assert flat.index(a) < flat.index(b)
    assert ["j3", "j4"] in STAGES
    assert not STEPS["j7"].retry and all(s.retry for k, s in STEPS.items() if k != "j7")
    assert ordered("j6") == ["j6", "j7", "j8"] and ordered("j3", "j4") == ["j3", "j4"]
    with pytest.raises(SystemExit):
        ordered("j99")
    for s in STEPS.values():
        assert importlib.util.find_spec(s.module) is not None, s.module


@pytest.fixture()
def fake_mods(tmp_path, monkeypatch):
    for name, body in {"m_ok": "pass", "m_exit0": "raise SystemExit(0)", "m_stop": "sys.exit(1)",
                       "m_stop_msg": "raise SystemExit('nhãn lạ')", "m_err": "raise ValueError('hỏng')"}.items():
        (tmp_path / f"{name}.py").write_text(f"import sys\n\ndef main():\n    {body}\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))


def test_run_module_status(fake_mods):
    from spark.pipeline.step import run_module
    assert run_module("m_ok")[:2] == ("succeeded", 0)
    assert run_module("m_exit0")[:2] == ("succeeded", 0)
    assert run_module("m_stop")[:2] == ("stopped", 3)
    assert run_module("m_stop_msg") == ("stopped", 3, "nhãn lạ")
    st, code, err = run_module("m_err")
    assert (st, code) == ("failed", 2) and "ValueError: hỏng" in err


def test_runner_stops_chain_and_retries(tmp_path):
    """Thay spark-submit bằng script giả: j2 lỗi một lần rồi đạt (thử lại), j7 tự dừng → không chạy j8."""
    log = tmp_path / "calls.txt"
    fake = tmp_path / "fake_submit.py"
    fake.write_text(textwrap.dedent(f"""
        import os, sys
        step, attempt = sys.argv[2], sys.argv[6]
        open(r"{log}", "a").write(step + ":" + attempt + "\\n")
        sys.exit(2 if (step == "j2" and attempt == "1") else 3 if step == "j7" else 0)
    """), encoding="utf-8")
    p = subprocess.run([sys.executable, "spark/pipeline/build_data_version.py", "--retry-wait", "0"], cwd=ROOT,
                       env={**os.environ, "SPARK_SUBMIT": f"{sys.executable} {fake}"}, capture_output=True, text=True)
    calls = log.read_text().split()
    assert p.returncode == 3, p.stdout + p.stderr
    assert calls == ["raw_files:1", "j1:1", "j1_colab:1", "j2:1", "j2:2", "repair:1", "j3:1", "j4:1", "j5:1", "j6:1", "j7:1"]
    assert "dừng ở j7" in p.stdout and "không tạo tag" in p.stdout
    for bad in (["--from", "j8", "--until", "j1"], ["--max-attempts", "0"]):
        q = subprocess.run([sys.executable, "spark/pipeline/build_data_version.py", *bad], cwd=ROOT,
                           env={**os.environ, "SPARK_SUBMIT": f"{sys.executable} {fake}"}, capture_output=True, text=True)
        assert q.returncode == 2 and "error" in q.stderr, bad


def test_commit_override(monkeypatch):
    from spark.common.lineage import code_commit
    monkeypatch.setenv("ROP_CODE_COMMIT", "abc123")
    assert code_commit() == "abc123"


@pytest.fixture(scope="module")
def spark():
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession
    s = SparkSession.builder.getOrCreate()
    if not s.catalog.tableExists("local.gold.manifest"):
        pytest.skip("chưa chạy J6")
    return s


def test_step_records_runs(spark):
    """J7 thật (ghi dq vào bảng tạm) → succeeded; J8 với bảng dq có lần sai → stopped, mã 3. Mỗi lần một dòng."""
    from pyspark.sql import functions as F
    from spark.jobs.j8_shard_tag import current_snapshot
    runs, dq = "local.test_pipe.runs", "local.test_pipe.results"
    spark.sql("CREATE NAMESPACE IF NOT EXISTS local.test_pipe")
    env = {**os.environ, "PIPELINE_RUNS_TABLE": runs, "DQ_TABLE": dq}
    try:
        p = subprocess.run(["spark-submit", "spark/pipeline/step.py", "j7", "--run-id", "t1"], cwd=ROOT, env=env,
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
        snap = current_snapshot(spark, "local.gold.manifest")
        spark.table(dq).where(F.col("manifest_snapshot") == snap).limit(1) \
             .withColumn("run_id", F.lit("r_fail")).withColumn("passed", F.lit(False)) \
             .withColumn("checked_at", F.current_timestamp() + F.expr("INTERVAL 1 HOUR")).writeTo(dq).append()
        p = subprocess.run(["spark-submit", "spark/pipeline/step.py", "j8", "--run-id", "t1", "--attempt", "2"],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        assert p.returncode == 3, p.stdout[-2000:] + p.stderr[-2000:]
        rows = {r.step: r for r in spark.table(runs).collect()}
        assert rows["j7"].status == "succeeded" and rows["j7"].output_table == dq and rows["j7"].output_rows >= 13
        assert rows["j7"].output_snapshot is not None and rows["j7"].seconds > 0 and rows["j7"].code_commit
        assert rows["j8"].status == "stopped" and rows["j8"].exit_code == 3 and rows["j8"].attempt == 2
    finally:
        spark.sql(f"DROP TABLE IF EXISTS {runs}")
        spark.sql(f"DROP TABLE IF EXISTS {dq}")
        spark.sql("DROP NAMESPACE IF EXISTS local.test_pipe")
