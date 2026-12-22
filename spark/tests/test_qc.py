"""J3: chỉ số QC trên ảnh dựng sẵn, khớp số đo của khảo sát trên ảnh thật, và job giữ dòng cho ảnh hỏng."""
import os

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
from spark.qc.measure import measure  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data", "raw")


def _png(a):
    ok, b = cv2.imencode(".png", a)
    assert ok
    return b.tobytes()


def test_synthetic_disc():
    a = np.zeros((100, 200), np.uint8)
    cv2.circle(a, (100, 50), 40, 200, -1)
    q = measure(_png(a))
    assert (q["width"], q["height"], q["flags"]) == (200, 100, [])
    assert abs(q["fov_ratio"] - (a > 10).mean()) < 1e-12 and 0.2 < q["fov_ratio"] < 0.3
    assert abs(q["brightness"] - a.mean()) < 1e-9 and q["blur_lapvar"] > 0


def test_flat_image_has_zero_sharpness():
    q = measure(_png(np.full((32, 32), 77, np.uint8)))
    assert q["blur_lapvar"] == 0 and q["contrast"] == 0 and q["brightness"] == 77


@pytest.mark.parametrize("data", [b"", b"not an image", b"\xff\xd8\xff\xe0" + b"\x00" * 50])
def test_bad_bytes(data):
    q = measure(data)
    assert q["flags"] == ["decode_failed"] and q["brightness"] is None


@pytest.mark.skipif(not os.path.isdir(RAW), reason="cần data/raw")
@pytest.mark.parametrize("source,path,tol", [
    ("shenzhen", lambda r: f"shenzhen/extracted/ROP dataset/image/{r.cls}/{r.file}", 1e-9),
    ("farfum", lambda r: f"farfum/extracted/{r.pid}/{r.file}", 1e-9),
    ("rop_vl", lambda r: f"rop_vl/extracted/Image/{r.cls}/{r.file}", 1e-9),
    ("ostrava", lambda r: f"ostrava/extracted/images/images/{r.rel}", 1e-9),          # khảo sát đo trên bản có chữ in đè
    ("hvdropdb", lambda r: f"hvdropdb/extracted/{r.rel}", None),                # khảo sát đo bằng Pillow
])
def test_matches_survey(source, path, tol):
    pd = pytest.importorskip("pandas")
    m = pd.read_csv(os.path.join(RAW, source, "_inspect", "manifest.csv"))
    if "is_mask" in m:
        m = m[~m.is_mask]
    for r in m.sample(25, random_state=7).itertuples():
        with open(os.path.join(RAW, path(r)), "rb") as f:
            q = measure(f.read())
        if tol is None:
            assert abs(q["brightness"] - r.brightness) < 1.0
            assert abs(q["blur_lapvar"] - r.blur_lapvar) / r.blur_lapvar < 0.15
        else:
            assert abs(q["brightness"] - r.brightness) < tol
            assert abs(q["blur_lapvar"] - r.blur_lapvar) < tol * max(1, r.blur_lapvar)


@pytest.fixture(scope="module")
def spark():
    SparkSession = pytest.importorskip("pyspark.sql").SparkSession
    s = SparkSession.builder.appName("test-j3").getOrCreate()
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()


def test_job_keeps_row_for_missing_or_bad_file(spark, tmp_path):
    from spark.jobs.j3_qc import build
    d = tmp_path / "farfum" / "extracted" / "p1"
    d.mkdir(parents=True)
    a = np.zeros((40, 40), np.uint8)
    cv2.circle(a, (20, 20), 15, 180, -1)
    (d / "ok.png").write_bytes(_png(a))
    (d / "bad.jpg").write_bytes(b"garbage")
    img = spark.createDataFrame([("i1", "farfum", "p1/ok.png"), ("i2", "farfum", "p1/bad.jpg"),
                                 ("i3", "farfum", "p1/missing.jpg")], "_id string, source string, source_path string")
    out = {r["_id"]: r for r in build(spark, img, raw=str(tmp_path), partitions=2).collect()}
    assert set(out) == {"i1", "i2", "i3"}
    assert out["i1"].flags == [] and out["i1"].width == 40 and out["i1"].qc_version == "qc-0.1"
    assert out["i2"].flags == ["decode_failed"] and out["i3"].flags == ["decode_failed"]


def test_ostrava_path_is_nested():
    from spark.jobs.j3_qc import local_path
    p = local_path("/r", "ostrava", "images_stack_without_captions/a.jpg")
    assert p.replace("\\", "/") == "/r/ostrava/extracted/images_stack_without_captions/images_stack_without_captions/a.jpg"
