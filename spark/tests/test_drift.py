"""Chỉ số drift: cùng phân bố → không báo, lệch → báo; KS khớp giá trị đã biết."""
import numpy as np

from spark.drift.metrics import P_ALERT, PSI_ALERT, compare, ks, mmd, psi


def test_psi_same_vs_shifted():
    r = np.random.default_rng(0)
    a, b = r.normal(size=5000), r.normal(size=5000)
    assert psi(a, b) < 0.02
    assert psi(a, r.normal(1, 1, 5000)) > PSI_ALERT
    assert psi(np.zeros(100), np.zeros(50)) < 1e-9                         # dữ liệu hằng, không chia cho 0


def test_ks():
    r = np.random.default_rng(1)
    d, p = ks(r.normal(size=2000), r.normal(size=2000))
    assert d < 0.05 and p > P_ALERT
    d, p = ks(r.normal(size=2000), r.normal(0.5, 1, 2000))
    assert d > 0.15 and p < 1e-6
    d, _ = ks([1, 2, 3], [4, 5, 6])
    assert d == 1.0
    a = np.repeat([640.0, 1240.0], [5000, 5000])
    d, p = ks(a, np.append(a, 640.0))                                     # D rất nhỏ khác 0 → không được báo
    assert 0 < d < 1e-3 and p == 1.0


def test_mmd():
    r = np.random.default_rng(2)
    _, p = mmd(r.normal(size=(300, 8)), r.normal(size=(300, 8)), n_perm=100)
    assert p > P_ALERT
    s, p = mmd(r.normal(size=(300, 8)), r.normal(0.5, 1, (300, 8)), n_perm=100)
    assert s > 0 and p < P_ALERT


def test_compare_flags_only_shifted_feature():
    r = np.random.default_rng(3)
    ref = {"a": r.normal(size=2000), "b": r.normal(size=2000)}
    cur = {"a": r.normal(size=800), "b": r.normal(2, 1, 800)}
    out = {(f, m): alert for f, m, _, _, _, alert in compare(ref, cur, r.normal(size=(200, 4)), r.normal(size=(200, 4)),
                                                              features=("a", "b"), n_perm=50)}
    assert out == {("a", "psi"): False, ("a", "ks"): False, ("b", "psi"): True, ("b", "ks"): True,
                   ("embedding", "mmd2"): False}
