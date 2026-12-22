"""J4: đặc trưng pHash và mạch máu, ứng viên LSH, thành phần liên thông, và tìm lại 22 cặp Shenzhen ↔ ROP-VL."""
import os

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
from spark.dedup.features import corr, features, hamming, phash64, vessel_desc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data", "raw")


def _fundus(seed, n=400):
    """Ảnh giả đáy mắt: đĩa sáng trên nền đen, mạch máu là các đường tối ngẫu nhiên."""
    r = np.random.default_rng(seed)
    a = np.zeros((n, n, 3), np.uint8)
    cv2.circle(a, (n // 2, n // 2), n // 2 - 10, (40, 120, 180), -1)
    for _ in range(40):
        p = r.integers(60, n - 60, 4)
        cv2.line(a, (int(p[0]), int(p[1])), (int(p[2]), int(p[3])), (20, 50, 90), int(r.integers(1, 4)))
    return a


def _jpeg(a, q=85):
    ok, b = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, q])
    assert ok
    return cv2.imdecode(b, cv2.IMREAD_COLOR)


def test_resized_reencoded_copy_matches():
    a = _fundus(1)
    b = _jpeg(cv2.resize(a, (256, 256), interpolation=cv2.INTER_AREA), 70)
    assert hamming(phash64(a), phash64(b)) <= 4
    assert corr(vessel_desc(a), vessel_desc(b)) > 0.8


def test_different_vessels_do_not_match():
    a, b = _fundus(1), _fundus(2)
    assert abs(corr(vessel_desc(a), vessel_desc(b))) < 0.3
    assert abs(corr(vessel_desc(a), vessel_desc(a)) - 1) < 1e-2


def test_phash_is_signed_int64_and_hamming():
    v = phash64(_fundus(3))
    assert -(1 << 63) <= v < (1 << 63)
    assert hamming(v, v) == 0 and hamming(0, -1) == 64 and hamming(0b1011, 0) == 3


def test_bad_bytes():
    assert features(b"") == (None, None) and features(b"junk") == (None, None)


@pytest.fixture(scope="module")
def spark():
    SparkSession = pytest.importorskip("pyspark.sql").SparkSession
    s = SparkSession.builder.appName("test-j4").getOrCreate()
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()


def test_lsh_finds_every_pair_within_7_bits(spark):
    from spark.jobs.j4_dedup import candidates
    rng = np.random.default_rng(0)
    base = int(rng.integers(0, 1 << 62))
    rows = [("x0", base)]
    for k in range(1, 8):                                          # lệch k bit rải đều qua các băng
        bits = rng.choice(64, k, replace=False)
        v = base
        for bt in bits:
            v ^= 1 << int(bt)
        rows.append((f"x{k}", v - (1 << 64) if v >= 1 << 63 else v))
    far = base ^ int("1" * 11, 2) << 3                             # lệch 11 bit: loại vì > MAX_HAMMING
    rows.append(("y", far))
    df = spark.createDataFrame(rows, "_id string, phash long")
    got = {(r.a, r.b): r.hamming for r in candidates(df, max_hamming=10).collect()}
    for k in range(1, 8):
        assert got[("x0", f"x{k}")] == k
    assert ("x0", "y") not in got


def test_components_min_label(spark):
    from spark.jobs.j4_dedup import components
    e = spark.createDataFrame([("c", "b"), ("b", "a"), ("e", "d")], "a string, b string")
    g = {r["_id"]: r.dup_group for r in components(e).collect()}
    assert g == {"a": "dg_a", "b": "dg_a", "c": "dg_a", "d": "dg_d", "e": "dg_d"}


@pytest.mark.skipif(not os.path.isfile(os.path.join(RAW, "rop_vl", "_inspect", "overlap_shenzhen.csv")),
                    reason="cần data/raw và bảng 22 cặp của khảo sát")
def test_recovers_22_shenzhen_ropvl_pairs(spark):
    pd = pytest.importorskip("pandas")
    from spark.jobs.j4_dedup import build
    ov = pd.read_csv(os.path.join(RAW, "rop_vl", "_inspect", "overlap_shenzhen.csv"))
    rows = [(f"r{i}", "rop_vl", "Image/" + a) for i, a in enumerate(ov.ropvl)]
    rows += [(f"s{i}", "shenzhen", "ROP dataset/image/" + b) for i, b in enumerate(ov.shz)]
    img = spark.createDataFrame(rows, "_id string, source string, source_path string")
    pairs, dedup = build(spark, img, raw=RAW, partitions=4)
    ok = {(r.a, r.b) for r in pairs.where("is_dup").collect()}
    assert all((f"r{i}", f"s{i}") in ok for i in range(len(ov))), "thiếu cặp đã biết"
    assert dedup.where("file_missing").count() == 0
    g = {r["_id"]: r.dup_group for r in dedup.collect()}
    assert all(g[f"r{i}"] is not None and g[f"r{i}"] == g[f"s{i}"] for i in range(len(ov)))
