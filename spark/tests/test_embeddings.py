"""J1 phần Colab: chỉ gộp đầu ra Colab hợp lệ; J4: cosine embedding trừ trung bình."""
import hashlib
import json

import numpy as np
import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")


def make_run(root, n=5, dim=4, kind="embedding", complete=True, pv="pv-0.1", bb="bb-1", bad=None):
    d = root / "landing" / "_colab" / f"kind={kind}" / f"pv={pv}" / f"backbone={bb}"
    d.mkdir(parents=True)
    ids = [f"img{i:03d}" for i in range(n)]
    t = pa.table({"image_id": ids, "backbone_version": [bb] * n, "preprocess_version": [pv] * n,
                  "dim": pa.array([dim] * n, pa.int32()),
                  "vec": pa.array([list(np.arange(dim, dtype=np.float32) + i) for i in range(n)], pa.list_(pa.float32(), dim)),
                  "pretrained": [True] * n})
    pq.write_table(t, d / "part-000.parquet")
    m = {"kind": kind, "preprocess_version": pv, "backbone_version": bb, "dim": dim, "n": n, "complete": complete,
         "parquet_sha256": hashlib.sha256((d / "part-000.parquet").read_bytes()).hexdigest(),
         "image_ids_sha256": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()}
    m.update(bad or {})
    (d / "_manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return str(d)


def test_check_accepts_valid_run(tmp_path):
    pytest.importorskip("pyspark")
    from spark.jobs.j1_colab import check, runs
    d = make_run(tmp_path)
    m, t = check(d)
    assert m is not None and t.num_rows == 5
    assert runs(str(tmp_path)) == [d]


@pytest.mark.parametrize("override,reason", [
    ({"complete": False}, "complete=False"),
    ({"parquet_sha256": "0" * 64}, "SHA256 parquet"),
    ({"n": 6}, "số dòng"),
    ({"image_ids_sha256": "0" * 64}, "danh sách image_id"),
    ({"dim": 8}, "cột dim"),
    ({"backbone_version": "khac"}, "tên thư mục"),
])
def test_check_rejects(tmp_path, override, reason):
    pytest.importorskip("pyspark")
    from spark.jobs.j1_colab import check
    m, why = check(make_run(tmp_path, bad=override))
    assert m is None and reason in why, why


def test_check_folder_names_exact(tmp_path):
    """Manifest ghi backbone là tiền tố của tên thư mục (resnet34 ⊂ resnet34.a1_in1k) → vẫn từ chối."""
    pytest.importorskip("pyspark")
    from spark.jobs.j1_colab import check
    m, why = check(make_run(tmp_path, bb="bb-1.x", bad={"backbone_version": "bb-1"}))
    assert m is None and "không khớp" in why
    m, why = check(make_run(tmp_path / "b", pv="pv-0.10", bad={"preprocess_version": "pv-0.1"}))
    assert m is None and "không khớp" in why


def test_smoke_runs_are_never_listed(tmp_path):
    pytest.importorskip("pyspark")
    from spark.jobs.j1_colab import runs
    make_run(tmp_path, kind="embedding_smoke")
    assert runs(str(tmp_path)) == []


def test_centered_cosine():
    pytest.importorskip("pyspark")
    from spark.jobs.j4_dedup import centered
    rng = np.random.default_rng(0)
    v = rng.normal(size=(200, 16)) + 10                      # mọi vector lệch chung một hướng → cosine thô ~1
    raw = v / np.linalg.norm(v, axis=1, keepdims=True)
    c = centered(v)
    assert np.allclose(np.linalg.norm(c, axis=1), 1, atol=1e-5)
    assert np.median(raw[:100] @ raw[100:].T) > 0.9 and abs(np.median(c[:100] @ c[100:].T)) < 0.1
