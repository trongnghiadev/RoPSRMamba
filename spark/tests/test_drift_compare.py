"""Phần so sánh của E14: chỉ số tính theo cửa sổ phải bằng hàm gốc, và luật báo đúng số cửa sổ."""
import numpy as np
import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("cv2")
from experiments import e14_compare as c  # noqa: E402
from spark.drift.metrics import ks  # noqa: E402

R = np.random.default_rng(0)
N, REF = 700, np.arange(400)
U = pd.DataFrame({"brightness": R.normal(100, 10, N).round(), "blur_lapvar": R.gamma(2, 30, N), "width": R.choice([640, 1240], N)})
U["height"] = 480
U["resolution"] = [f"{w}x480" for w in U.width]
VEC = R.normal(size=(N, 8)).astype(np.float32)
GRAMS = c.grams_of(U, VEC.copy(), np.zeros(N, bool), REF)
IDX = R.integers(400, N, 230)                                 # có ảnh lặp; 30 ảnh lẻ ở cuối bị bỏ


def test_ks_matches_the_two_sample_function():
    s = c.Stats(U, GRAMS, REF)(IDX, 100)
    for f in c.KS_FEATURES:
        want = [ks(U[f].values[REF], U[f].values[IDX[i:i + 100]])[0] for i in (0, 100)]
        assert s["ks", f] == pytest.approx(want, abs=1e-12)


def test_mmd_matches_the_pairwise_definition():
    s = c.Stats(U, GRAMS, REF)(IDX, 100)
    for k, g in GRAMS.items():
        x, g = IDX[:100], g.astype(float)
        off = lambda i: (g[np.ix_(i, i)].sum() - np.trace(g[np.ix_(i, i)])) / (len(i) * (len(i) - 1))   # noqa: E731
        assert s[k, "tất cả"].shape == (2,)
        assert s[k, "tất cả"][0] == pytest.approx(off(REF) + off(x) - 2 * g[np.ix_(REF, x)].mean(), abs=1e-5)


def test_ks_limit_is_the_p_value_cut():
    lim = c.ks_limit(1500, 100)
    ref = np.arange(1500) / 1500
    for shift in np.arange(0, 0.4, 0.013):
        d, p = ks(ref, np.arange(100) / 100 + shift)
        if abs(d - lim) > 0.01:                               # lưới 1/100 ảnh
            assert (d > lim) == (p < 0.01)


def test_streak_one_and_two():
    s = {"a": np.array([0, 2, 0, 2, 2]), "b": np.array([2, 0, 0, 0, 0])}
    t = {"a": 1, "b": 1}
    assert c.over(s, t, 1).tolist() == [True, True, False, True, True]
    assert c.over(s, t, 2).tolist() == [False, False, False, False, True]       # hai chỉ số khác nhau không cộng dồn


def test_fit_keeps_the_group_rate_and_the_psi_floor():
    peaks = [{("ks", "x"): a, ("ks", "y"): b} for a, b in R.random((1000, 2))]
    t = c.fit(peaks, [("ks", "x"), ("ks", "y")])
    assert 0.01 < np.mean([any(row[k] > t[k] for k in t) for row in peaks]) <= 0.05
    assert c.fit([{("psi", "resolution"): 0.01}] * 50, [("psi", "resolution")]) == {("psi", "resolution"): c.FLOOR}


def test_conventional_mmd_limit_never_compares_an_image_with_itself():
    g = GRAMS["mmd_emb"][:400, :400].copy()
    got = c.null_mmd(np.random.default_rng(1), g, 100, reps=1)[0]
    a = np.random.default_rng(1).choice(400, 100, replace=False)
    st = c.Stats(U.iloc[:400], {"mmd_emb": g}, np.setdiff1d(np.arange(400), a))
    assert got == pytest.approx(st(a, 100, ("mmd_emb",))["mmd_emb", "tất cả"][0], abs=1e-5)
    assert abs(c.null_mmd(np.random.default_rng(2), g, 100, reps=300).mean()) < 5e-4      # ước lượng không chệch


def test_psi_matches_the_online_detector_counts():
    from spark.drift.online import bin_of, psi_counts
    st = c.Stats(U, GRAMS, REF)
    s = st(IDX, 100, ("psi",))
    for f, h in st.hist.items():
        n = np.bincount([bin_of(st.hist, f, v) for v in U[f].iloc[IDX[100:200]]], minlength=len(h["counts"]))
        assert s["psi", f][1] == pytest.approx(psi_counts(h["counts"], n))


def test_cell_reports_only_after_the_incident(monkeypatch):
    n = 900
    r = np.random.default_rng(4)
    u = pd.DataFrame({"brightness": r.normal(100, 10, n), "blur_lapvar": r.gamma(2, 30, n), "width": 640, "height": 480,
                      "resolution": "640x480", "patient_key": np.arange(n), "case_id": np.arange(n)})
    u.loc[800:, ["width", "height", "resolution"]] = [2040, 2040, "2040x2040"]
    rows = {"train": np.arange(500), "live": np.arange(500, 800), "đổi máy": np.arange(800, n)}
    at = {k: {"rows": v, "visits": [np.array([i]) for i in v]} for k, v in rows.items()}
    monkeypatch.setattr(c, "universe", lambda name: (u, r.normal(size=(n, 4)).astype(np.float32), np.zeros(n, bool), at))
    out = pd.DataFrame(c.cell(("x", 0, 10, 5, 5, 10)), columns=["name", "seed", "inc", "plan", "how", "v"])
    late = out[out.inc == "đổi máy"].groupby("plan").v
    # cần hai cửa sổ; cửa sổ đang dở có dưới 10 ảnh cỡ mới thì có thể chưa vượt ngưỡng, khi đó phải chờ thêm một cửa sổ
    assert late.min()["trực tuyến, psi"] > 100 and late.max()["trực tuyến, psi"] < 210
    assert 0 < late.min()["cuối ngày, 50 ảnh/ngày"] and late.max()["cuối ngày, 50 ảnh/ngày"] <= 100
