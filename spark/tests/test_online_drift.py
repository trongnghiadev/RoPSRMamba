"""Phát hiện drift theo cửa sổ: đúng lúc báo, không báo khi phân bố giữ nguyên, độ phân giải là hạng mục."""
import json

import numpy as np
import pytest

from spark.drift.metrics import psi
from spark.drift.online import OTHER, Detector, bin_of, build_reference, psi_counts

R = np.random.default_rng(0)
REF = build_reference({"brightness": R.normal(100, 10, 5000), "blur_lapvar": R.gamma(2, 30, 5000), "resolution": ["640x480"] * 4990 + ["1x1"] * 10})
LIMITS = {"brightness": 0.3, "blur_lapvar": 0.3, "resolution": 0.3}


def feed(det, n, bright=100, size="640x480", seed=1):
    r = np.random.default_rng(seed)
    out = [det.add({"brightness": r.normal(bright, 10), "blur_lapvar": r.gamma(2, 30), "resolution": size}) for _ in range(n)]
    return [x for x in out if x]


def test_alert_only_after_two_windows_in_a_row():
    d = Detector(REF, LIMITS)
    assert [x["alert"] for x in feed(d, 300)] == [[], [], []]
    assert [x["alert"] for x in feed(d, 100, bright=60)] == [[]]                # một cửa sổ lệch thì chưa báo
    assert [x["alert"] for x in feed(d, 100)] == [[]]                           # về bình thường: đếm lại từ đầu
    assert [x["alert"] for x in feed(d, 300, bright=60)] == [[], ["brightness"], ["brightness"]]


def test_new_resolution_is_seen_even_when_reference_has_one_size():
    assert psi([640.0] * 100, [2040.0] * 100) == 0                               # vì sao không dùng metrics.psi cho cỡ ảnh
    assert REF["resolution"]["names"] == ["640x480", OTHER] and bin_of(REF, "resolution", "2040x2040") == 1
    assert feed(Detector(REF, LIMITS), 200, size="2040x2040")[-1]["alert"] == ["resolution"]


def test_partial_window_and_missing_values():
    d = Detector(REF, LIMITS)
    assert feed(d, 99) == []
    r = d.add({"brightness": None, "blur_lapvar": float("nan")})
    assert set(r["psi"]) == set(LIMITS) and r["alert"] == []
    empty = [d.add({}) for _ in range(200)][-1]
    assert empty["psi"] == dict.fromkeys(LIMITS) and empty["alert"] == []


def test_counts_and_reference_survive_json():
    ref = json.loads(json.dumps(REF))
    assert ref == REF and sum(ref["brightness"]["counts"]) == 5000
    assert psi_counts([10, 10], [10, 10]) == pytest.approx(0)
    many = psi_counts([10, 30], [[10, 30], [30, 10]])
    assert many.shape == (2,) and many[0] < 1e-9 < many[1]


def test_value_on_an_edge_goes_to_the_upper_bin():
    e = REF["brightness"]["edges"]
    assert bin_of(REF, "brightness", e[0]) == 1 and bin_of(REF, "brightness", -1) == 0 and bin_of(REF, "brightness", 1e9) == len(e)


def test_few_measurements_give_no_verdict():
    r = np.random.default_rng(3)
    d = Detector(REF, LIMITS)
    row = lambda: {"brightness": r.normal(100, 10), "blur_lapvar": r.gamma(2, 30), "resolution": "640x480"}   # noqa: E731
    out = [d.add(row() if i % 10 == 0 else {}) for i in range(300)]
    assert [x["psi"] for x in out if x] == [dict.fromkeys(LIMITS)] * 3
    half = [d.add(row() if i % 2 == 0 else {}) for i in range(100)][-1]
    assert None not in half["psi"].values()


def test_reference_drops_missing_and_groups_rare_sizes():
    ref = build_reference({"brightness": [1.0, None, 2.0], "blur_lapvar": [1.0, float("nan")], "resolution": ["a"] * 198 + ["b", None, "c"]})
    assert sum(ref["brightness"]["counts"]) == 2 and ref["resolution"] == {"names": ["a", OTHER], "counts": [198, 2]}
    with pytest.raises(ValueError):
        build_reference({"brightness": [None], "blur_lapvar": [1.0], "resolution": ["a"]})


def test_experiment_counts_like_the_detector():
    pd = pytest.importorskip("pandas")
    pytest.importorskip("cv2")
    e14 = pytest.importorskip("experiments.e14_online_drift")
    r, seen = np.random.default_rng(5), 0
    for _ in range(20):
        n = 1050
        d = pd.DataFrame({"brightness": r.normal(100 + 12 * (np.arange(n) // 150 % 2), 10), "blur_lapvar": r.gamma(2, 30, n),
                          "resolution": np.where(np.arange(n) // 210 % 2, "2x2", "640x480")})
        hit = e14.alerts(e14.windows(REF, e14.binned(REF, d), np.arange(n), 100), LIMITS)
        det = Detector(REF, LIMITS)
        out = [x for x in (det.add(x) for x in d.to_dict("records")) if x]
        assert hit.tolist() == [bool(x["alert"]) for x in out]
        seen += hit.sum()
    assert 0 < seen < 200
