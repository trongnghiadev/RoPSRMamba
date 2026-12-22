"""Chạy một bước của build_data_version rồi ghi một dòng vào `<catalog>.ops.pipeline_runs` (đề tài §6.3, §6.5).

    spark-submit spark/pipeline/step.py j3 --run-id bdv-... --attempt 1 --engine local

Job chạy ngay trong tiến trình này (gọi main() của module), nên mã job không phải sửa. Kết quả:
- main() chạy xong, hoặc sys.exit(0) → `succeeded`, thoát 0;
- job tự dừng bằng sys.exit(mã khác 0) / SystemExit("lý do") (J7 contract sai, J8 chặn tạo tag, J2 nhãn lạ) →
  `stopped`, thoát 3, bộ điều phối không thử lại;
- lỗi khác → `failed`, thoát 2, bộ điều phối thử lại nếu bước cho phép.
Dòng ghi: run_id, bước, lần thử, engine, trạng thái, lỗi, thời gian, số lõi, vCPU-giờ (số lõi × thời gian, cận
trên), bảng đầu ra (số dòng, snapshot hiện hành), commit mã nguồn. Chưa có so với §6.2/§10: `fence` (khóa phân tán
§6.14.1 chưa làm), số dòng vào, chi phí ước tính, cấu hình máy, `data_version` (xem `gold.data_versions`).
Job đạt mà không ghi được dòng thì vẫn thoát 0 (chỉ cảnh báo), để không chạy lại job đã xong.
Bảng đích đổi được bằng PIPELINE_RUNS_TABLE (cho test).
"""
import argparse
import importlib
import os
import sys
import time
import traceback
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from spark.common.lineage import code_commit  # noqa: E402
from spark.pipeline.steps import FAILED, OK, STEPS, STOPPED  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
RUNS = os.environ.get("PIPELINE_RUNS_TABLE", f"{CATALOG}.ops.pipeline_runs")
SCHEMA = ("run_id string, step string, attempt int, engine string, status string, exit_code int, error string, "
          "started_at timestamp, ended_at timestamp, seconds double, cores int, vcpu_hours double, "
          "output_table string, output_rows long, output_snapshot long, code_commit string")


def run_module(name):
    """Gọi main() của module `name` → (trạng thái, mã thoát, lỗi)."""
    argv = sys.argv
    try:
        mod = importlib.import_module(name)
        sys.argv = [mod.__file__]          # job có argparse (repair/run.py) nhận tham số mặc định
        mod.main()
        return "succeeded", OK, None
    except SystemExit as e:
        if e.code in (None, 0):
            return "succeeded", OK, None
        return "stopped", STOPPED, str(e.code)[:2000]
    except Exception:                      # noqa: BLE001 — ghi lại mọi lỗi của job
        return "failed", FAILED, traceback.format_exc()[-2000:]
    finally:
        sys.argv = argv


def output_info(spark, table):
    if not table or not spark.catalog.tableExists(table):
        return None, None
    rows = spark.table(table).count()
    snap = spark.sql(f"SELECT snapshot_id FROM {table}.history WHERE is_current_ancestor "
                     "ORDER BY made_current_at DESC LIMIT 1").first()
    return rows, (snap[0] if snap else None)


def record(row):
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.appName("pipeline-runs").getOrCreate()   # job đã stop() thì tạo phiên mới
    row["cores"] = spark.sparkContext.defaultParallelism
    row["vcpu_hours"] = round(row["cores"] * row["seconds"] / 3600, 4)
    row["output_rows"], row["output_snapshot"] = output_info(spark, row["output_table"])
    df = spark.createDataFrame([row], SCHEMA)
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {RUNS.rsplit('.', 1)[0]}")
    if spark.catalog.tableExists(RUNS):
        df.writeTo(RUNS).append()
    else:
        df.writeTo(RUNS).create()
    spark.stop()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("step", choices=sorted(STEPS))
    p.add_argument("--run-id", default=None)
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--engine", default="local", choices=["local", "ec2", "glue"])
    a = p.parse_args(argv)
    step = STEPS[a.step]
    t0, start, commit = time.time(), datetime.now(timezone.utc), code_commit()   # commit của mã sắp chạy
    status, code, err = run_module(step.module)
    secs = round(time.time() - t0, 1)
    out = (step.output_env and os.environ.get(step.output_env)) or f"{CATALOG}.{step.output}"
    row = {"run_id": a.run_id or f"adhoc-{start:%Y%m%d%H%M%S}", "step": a.step, "attempt": a.attempt,
           "engine": a.engine, "status": status, "exit_code": code, "error": err,
           "started_at": start.replace(tzinfo=None), "ended_at": datetime.now(timezone.utc).replace(tzinfo=None),
           "seconds": secs, "output_table": out, "code_commit": commit}
    try:
        record(row)
    except Exception:                      # noqa: BLE001
        traceback.print_exc()
        print(f"[{a.step}] CẢNH BÁO: không ghi được {RUNS}")
    print(f"[{a.step}] {status} sau {secs} s (lần {a.attempt})" + (f": {err.splitlines()[-1]}" if err else ""))
    sys.exit(code)


if __name__ == "__main__":
    main()
