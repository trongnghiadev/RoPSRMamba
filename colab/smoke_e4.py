"""Chạy thử colab/e4_formats.ipynb trên CPU: 1 shard, một mô hình nhẹ, một bước huấn luyện mỗi cấu hình. Chỉ kiểm mã chạy
hết; số đo không dùng được. Cần Linux: DataLoader nhiều worker của torch 2.14 trên Windows + Python 3.15 bị access violation
với cả dataset tối giản.
    python colab/smoke_e4.py [LAKE_DIR]
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    sys.path.insert(0, HERE)
    lake = sys.argv[1] if len(sys.argv) > 1 else "work/lake"
    with open(os.path.join(HERE, "e4_formats.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]) for c in json.load(f)["cells"] if c["cell_type"] == "code"]
    module = next(c for c in cells if c.startswith("%%writefile")).split("\n", 1)[1]
    with open(os.path.join(HERE, "e4_formats.py"), encoding="utf-8") as f:
        assert module.rstrip() == f.read().rstrip(), "notebook cũ hơn e4_formats.py: chạy colab/make_e4_nb.py"
    cells = [c for c in cells if not c.startswith("%")]
    with tempfile.TemporaryDirectory() as tmp:
        ns = {}
        exec(cells[0], ns)
        ns.update(SOURCE="local", LAKE_DIR=lake, WORK=tmp, LIMIT_SHARDS=1, RUNS=1, TRAIN_RUNS=1, LOADER_IMAGES=200, BATCH=4,
                  MODELS=["mobilenetv3_small_050"], STEPS=1, WARMUP=1)
        for c in cells[1:]:
            exec(c, ns)
    assert len(ns["loader_sum"]) == 6 and all(r["img_s"] > 0 for r in ns["loader_sum"])
    assert len(ns["train_sum"]) == 7 and all(r["img_s"] > 0 and 0 <= r["wait_pct"] <= 100 for r in ns["train_sum"])
    assert "bench_e4_smoke" in ns["OUT"]
    print("OK")


if __name__ == "__main__":            # DataLoader trên Windows nạp lại tệp này ở mỗi worker
    main()
