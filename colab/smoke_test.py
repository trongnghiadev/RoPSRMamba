"""Chạy thử colab/embedding.ipynb trên máy, CPU, không tải trọng số: SOURCE="local", PRETRAINED=False, 1 shard.
Kiểm đường đi shard → SHA256 → embedding → Parquet + manifest, không kiểm chất lượng embedding.
    python colab/smoke_test.py [LAKE_DIR]
Cần torch, timm, pyarrow, pillow (không cần webdataset, boto3).
"""
import json
import os
import sys

import pyarrow.parquet as pq

lake = sys.argv[1] if len(sys.argv) > 1 else "work/lake"
nb = json.load(open(os.path.join(os.path.dirname(__file__), "embedding.ipynb"), encoding="utf-8"))
cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
cells = [c for c in cells if not c.lstrip().startswith("%pip")]
ns = {}
exec(cells[0], ns)                                          # cấu hình gốc, rồi ghi đè cho chạy thử
ns.update(SOURCE="local", LAKE_DIR=lake, PRETRAINED=False, LIMIT_SHARDS=1, BATCH=16)
for c in cells[1:]:
    exec(c, ns)
out = os.path.join(lake, ns["OUT_PREFIX"])
t = pq.read_table(os.path.join(out, "part-000.parquet"))
m = json.load(open(os.path.join(out, "_manifest.json"), encoding="utf-8"))
first = ns["manifest"]["shards"][0]
assert t.num_rows == m["n"] == first["n"], (t.num_rows, m["n"], first["n"])
assert t.column("image_id").to_pylist() == sorted(t.column("image_id").to_pylist())
assert t.schema.field("vec").type.list_size == m["dim"] == 512
assert m["complete"] is False and m["pretrained"] is False and m["kind"] == "embedding_smoke" and "kind=embedding_smoke/" in ns["OUT_PREFIX"]
assert t.column("pretrained").to_pylist() == [False] * t.num_rows
print(f"OK: {t.num_rows} vector {m['dim']} chiều từ {first['uri']}")
