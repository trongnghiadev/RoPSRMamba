"""E4: ba cách đóng gói phải chứa cùng ảnh, cùng nhãn; chia worker không mất, không trùng ảnh."""
import io
import json
import os
import sys
import tarfile

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import e4_formats as e4  # noqa: E402

N = 330                                     # 3 shard × 110 ảnh: > 1 row group mỗi tệp


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    d = tmp_path_factory.mktemp("e4")
    rng, tars, want = np.random.default_rng(0), [], {}
    for k in range(3):
        p = d / f"src-{k}.tar"
        with tarfile.open(p, "w") as t:
            for i in range(110):
                key, buf = f"img-{k}-{i:03d}", io.BytesIO()
                Image.fromarray(rng.integers(0, 256, (16, 16, 3), dtype=np.uint8)).save(buf, "PNG")
                want[key] = (buf.getvalue(), i % 2)
                for name, b in ((f"{key}.png", buf.getvalue()), (f"{key}.json", json.dumps({"rop_binary": i % 2}).encode())):
                    ti = tarfile.TarInfo(name)
                    ti.size = len(b)
                    t.addfile(ti, io.BytesIO(b))
        tars.append(str(p))
    return str(d / "out"), e4.prepare(tars, str(d / "out")), want


@pytest.mark.parametrize("layout", e4.LAYOUTS)
@pytest.mark.parametrize("workers", [1, 2, 4])
def test_same_samples(data, layout, workers):
    out, _, want = data
    got = [s for w in range(workers) for s in e4.read(f"{out}/png", layout, 7, w, workers)]
    assert len(got) == N
    assert {k: (b, y) for k, b, y in got} == want


def test_jpeg_same_bytes_and_decode(data):
    out, _, _ = data
    a, b, c = ({k: (d, y) for k, d, y in e4.read(f"{out}/jpeg", lay)} for lay in e4.LAYOUTS)
    assert a == b == c and len(a) == N
    x = e4.decode(next(iter(a.values()))[0])
    assert x.shape == (3, 16, 16) and x.dtype == np.uint8


@pytest.mark.parametrize("layout", e4.LAYOUTS)
def test_shuffle_by_seed(data, layout):
    out, _, _ = data
    ids = [[k for k, _, _ in e4.read(f"{out}/png", layout, s)] for s in (1, 1, 2)]
    assert ids[0] == ids[1] != ids[2]


def test_sizes_and_requests(data):
    _, sizes, _ = data
    n = {(r["codec"], r["layout"]): r for r in sizes}
    assert n["png", "files"]["objects"] == N == n["png", "files"]["s3_get"]
    assert n["png", "tar"]["objects"] == n["png", "parquet"]["objects"] == 3
    assert e4.s3_get([1, e4.PART - 1, e4.PART, e4.PART + 1]) == 1 + 1 + 1 + 2


def test_incomplete_sample(tmp_path):
    p = tmp_path / "bad.tar"
    with tarfile.open(p, "w") as t:
        t.addfile(tarfile.TarInfo("a.png"))
    with pytest.raises(ValueError):
        list(e4.tar_samples(str(p)))


def test_summary():
    rows = [{"k": "a", "v": 1.0}, {"k": "a", "v": 3.0}, {"k": "a", "v": 2.0}, {"k": "b", "v": None}]
    a, b = e4.summary(rows, ["k"], ["v"])
    assert (a["v"], a["v_min"], a["v_max"], a["runs"]) == (2.0, 1.0, 3.0, 3) and b["v"] is None
