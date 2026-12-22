"""build_data_version: chạy J1 → J8 bằng một lệnh (đề tài §6.3, Điều phối), bản cục bộ của state machine
Step Functions cùng tên (infra/rop_infra/pipeline.py). Thứ tự và chính sách thử lại lấy từ spark/pipeline/steps.py:

    raw_files → J1 → J1 Colab → J2 → repair → J3 → J4 → J5 → J6 → J7 → J8

Mỗi bước là một lần spark-submit spark/pipeline/step.py (một JVM mới, ghi một dòng `ops.pipeline_runs` mỗi lần thử).
Lỗi thì thử lại (tối đa --max-attempts lần, trừ J7); job tự dừng (contract sai, chặn tạo tag) thì dừng cả chuỗi
ngay, không chạy bước sau. Cùng một run_id cho cả chuỗi. Chạy tiếp từ một bước: --from j6.

    docker compose -f docker/compose.yaml exec spark python3 spark/pipeline/build_data_version.py
"""
import argparse
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from spark.common.lineage import code_commit  # noqa: E402
from spark.pipeline.steps import OK, STEPS, STOPPED, ordered  # noqa: E402


def run_step(step, run_id, max_attempts, wait, engine, submit):
    """→ (mã thoát cuối, số lần thử, giây)."""
    t0 = time.time()
    for attempt in range(1, max_attempts + 1):
        rc = subprocess.run([*submit, os.path.join(ROOT, "spark", "pipeline", "step.py"), step, "--run-id", run_id,
                             "--attempt", str(attempt), "--engine", engine], cwd=ROOT).returncode
        if rc == OK or rc == STOPPED or not STEPS[step].retry or attempt == max_attempts:
            return rc, attempt, round(time.time() - t0)
        print(f"[{step}] lỗi (mã {rc}), thử lại sau {wait} s")
        time.sleep(wait)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--from", dest="start", default=None, help="bắt đầu từ bước này")
    p.add_argument("--until", default=None, help="dừng sau bước này")
    p.add_argument("--max-attempts", type=int, default=2)
    p.add_argument("--retry-wait", type=int, default=10)
    p.add_argument("--engine", default="local")
    p.add_argument("--run-id", default=None)
    a = p.parse_args(argv)
    if a.max_attempts < 1:
        p.error("--max-attempts phải ≥ 1")
    run_id = a.run_id or f"bdv-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:4]}"
    submit = os.environ.get("SPARK_SUBMIT", "spark-submit").split()
    steps = ordered(a.start, a.until)
    if not steps:
        p.error(f"không có bước nào từ {a.start} đến {a.until}")
    os.environ["ROP_CODE_COMMIT"] = code_commit() or ""   # một commit cho cả chuỗi, kể cả khi HEAD đổi giữa chừng
    print(f"build_data_version {run_id} (commit {os.environ['ROP_CODE_COMMIT'][:7] or '?'}): {' → '.join(steps)}")
    done, rc = [], OK
    for s in steps:
        rc, attempts, secs = run_step(s, run_id, a.max_attempts, a.retry_wait, a.engine, submit)
        done.append((s, rc, attempts, secs))
        if rc != OK:
            break
    print(f"\nbuild_data_version {run_id}")
    for s, r, n, secs in done:
        print(f"  {s:<10} {'đạt' if r == OK else 'dừng' if r == STOPPED else 'lỗi'}  {secs:>5} s  {n} lần")
    if rc != OK:
        print(f"  dừng ở {done[-1][0]}; các bước sau không chạy" + (", không tạo tag" if done[-1][0] != "j8" else ""))
    sys.exit(rc)


if __name__ == "__main__":
    main()
