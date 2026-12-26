"""E11: cách dựng phiên bản dữ liệu, chia phần, AUC có trọng số. Dữ liệu tổng hợp."""
import numpy as np
import pytest

from experiments import e11_repair as e
from experiments.ensemble import auc


def row(path, image, patient="1", y="1", source="ostrava", split="train", group=None, dup="", status="ingested"):
    return {"source": source, "source_path": path, "image_id": image, "patient_raw": patient, "rop_binary": y, "status": status,
            "dup_group": dup, "split": split, "split_group": group or f"g{patient}"}


ROWS = [row("1", "A"), row("2", "A"),                              # cùng một ảnh, hai tệp
        row("3", "B", "2", dup="d"), row("4", "C", "3", dup="d", group="g2"),   # hai bệnh nhân ghi khác mã, ảnh gần trùng
        row("5", "D", "4", y=""),                                  # không nhãn
        row("6", "E", "5", split="", status="excluded"),           # bị cách ly
        row("7", "S", "6", source="shenzhen", split="test_external"), row("8", "T", "7", source="shenzhen", split="test_external", group="g8"),
        row("9", "U", "8", source="rop_vl", split="", group="g8"), # nối với Shenzhen nên J6 loại
        row("10", "H", "", source="hvdropdb", group="gH")]


def test_versions():
    v = e.versions(ROWS)
    paths = {k: sorted(int(r["source_path"]) for r in rs) for k, rs in v.items()}
    assert paths["a"] == [1, 2, 3, 4, 6, 9, 10]                    # mọi tệp có nhãn, trừ nguồn test ngoài
    assert paths["b"] == [1, 3, 6, 9, 10]                          # một ảnh mỗi nhóm trùng, vẫn còn ảnh bị cách ly
    assert paths["c"] == paths["c_anh"] == paths["d"] == [1, 3, 4, 10]
    unit = {k: {r["source_path"]: r["unit"] for r in rs} for k, rs in v.items()}
    assert len(set(unit["a"].values())) == 7 and len(set(unit["c_anh"].values())) == 4
    assert unit["b"]["1"] == "ostrava:1" and unit["b"]["10"] == "H"
    assert unit["c"]["3"] == unit["c"]["4"] == unit["d"]["3"] == "g2"


def test_external_never_seen_by_any_version():
    assert [r["image_id"] for r in e.external(ROWS)] == ["S"]


def test_pairs_won_matches_plain_auc_and_repeats():
    rng = np.random.default_rng(0)
    y, z = rng.integers(0, 2, 60), rng.integers(0, 9, 60) / 3      # có đồng hạng
    n = rng.integers(0, 4, 60)
    a, b = e.pairs_won(y, z, np.vstack([np.ones(60), n]))
    assert a[0] / b[0] == pytest.approx(auc(y, z))
    assert a[1] / b[1] == pytest.approx(auc(np.repeat(y, n), np.repeat(z, n)))    # trọng số = lặp lại dòng


def test_auc_ignores_pairs_across_folds_and_sources():
    y, part = np.array([1, 0, 1, 0]), np.array([[0, 0, 1, 1]])
    z = np.array([[2., 1., -5., -6.]])                             # đúng trong từng phần, sai giữa hai phần
    assert e.auc_in(y, z, part, np.ones((1, 4)))[0] == 1.0
    one = np.zeros((1, 4), dtype=int)
    assert e.auc_in(y, z, one, np.ones((1, 4)))[0] == 0.75
    assert e.auc_in(y, z, one, np.ones((1, 4)), np.array(["p", "p", "q", "q"]))[0] == 1.0


def data(n_groups=60, per=6, seed=0):
    """Nhãn theo nhóm không liên quan tới đặc trưng chung; ảnh cùng nhóm gần giống nhau. Không có gì để học ngoài việc nhớ nhóm."""
    rng = np.random.default_rng(seed)
    g = np.repeat(np.arange(n_groups), per)
    y = (np.arange(n_groups) % 2)[g]
    return rng.normal(size=(n_groups, 20))[g] + 0.1 * rng.normal(size=(len(g), 20)), y, g.astype(str)


def test_leak_inflates_and_group_split_does_not():
    x, y, g = data()
    src, w = np.full(len(y), "s"), np.ones((1, len(y)))
    alone = np.arange(len(y)).astype(str)
    leak = e.auc_in(y, *e.oof(x, y, alone, src, e.neighbours, repeats=2), w)[0]
    fair = e.auc_in(y, *e.oof(x, y, g, src, e.neighbours, repeats=2), w)[0]
    assert leak > 0.99 and abs(fair - 0.5) < 0.15


def test_groups_never_cross_folds_and_training_excludes_test():
    x, y, g = data(20)
    seen = []

    def fit(a, b, q):
        seen.append(({r.tobytes() for r in a}, {r.tobytes() for r in q}))
        return np.zeros(len(q))
    ok = np.arange(len(y)) % 5 != 0
    z, part = e.oof(x, y, g, np.full(len(y), "s"), fit, ok, repeats=2)
    assert all(len(set(p[g == k])) == 1 for p in part for k in set(g))
    assert (part[0] != part[1]).any()
    dropped = {r.tobytes() for r in x[~ok]}
    assert all(not a & q and not a & dropped for a, q in seen)      # ảnh nghi sai nhãn không vào huấn luyện
    assert dropped <= set().union(*(q for _, q in seen))           # nhưng vẫn được chấm


def test_leaks():
    rows = [row("1", "A"), row("2", "A"), row("3", "B"), row("4", "C", "2")]
    r = e.leaks(rows, np.array([[0, 1, 0, 0]]))
    assert r == {"same_image": 0.5, "same_group": 0.75}
    assert e.leaks(rows, np.array([[0, 0, 0, 1]])) == {"same_image": 0.0, "same_group": 0.0}


def test_run_end_to_end():
    x, y, g = data(40, 5)
    rows = [row(f"{i:03}", f"i{i}", g[i], str(y[i])) for i in range(len(y))]
    rows += [row(f"s{i}", f"s{i}", f"s{i}", str(i % 2), "shenzhen", "test_external") for i in range(10)]
    vec = {r["image_id"]: v for r, v in zip(rows, np.vstack([x, np.random.default_rng(1).normal(size=(10, 20))]))}
    out = e.run(rows, vec, {"i3"}, {"5-NN": e.neighbours}, 2, 50)
    m = out["models"]["5-NN"]
    assert out["external_n"] == 10 and out["arms"]["d"]["trained_without"] == 1
    assert out["arms"]["c"]["same_group"] == 0 and out["arms"]["a"]["same_group"] > 0.9
    d = m["minus"]["c_anh - c"]["auc"]
    assert d["value"] == pytest.approx(m["c_anh"]["auc"]["value"] - m["c"]["auc"]["value"]) and d["low"] > 0
    assert m["c"]["auc"]["low"] <= m["c"]["auc"]["value"] <= m["c"]["auc"]["high"]


def test_logistic_learns():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(300, 5))
    y = (x[:, 0] + 0.1 * rng.normal(size=300) > 0).astype(int)
    assert auc(y[200:], e.logistic(x[:200], y[:200], x[200:], 1.0)) > 0.95


def test_auc_adds_pairs_over_folds():
    y, part = np.array([1, 0, 1, 0, 0, 0]), np.array([[0, 0, 1, 1, 1, 1]])
    z = np.array([[1., 2., 9., 1., 2., 3.]])                       # phần 0: sai 1 cặp; phần 1: đúng 3 cặp
    assert e.auc_in(y, z, part, np.ones((1, 6)))[0] == 0.75


def test_summary_uses_the_bootstrap_rows():
    s = e.summary(np.array([0.5, *np.linspace(0, 1, 101)]))
    assert (s["value"], round(s["low"], 3), round(s["high"], 3)) == (0.5, 0.025, 0.975)


def test_neighbours_vote_for_and_against():
    x = np.array([[5., 0], [5, .1], [5, .2], [-5, 0], [-5, .1], [-5, .2]])
    s = e.neighbours(x, np.array([1, 1, 1, 0, 0, 0]), np.array([[4., 0], [-4, 0]]), 3)
    assert s[0] > 2.9 and s[1] < -2.9


def test_scaling_uses_training_rows_only():
    x, y = np.random.default_rng(0).normal(size=(80, 3)), np.arange(80) % 2
    x[:, 0] += y
    q = np.random.default_rng(1).normal(size=(5, 3))
    for fit in (e.logistic, e.neighbours):
        far = np.vstack([q, np.full((50, 3), 1e3)])                # thêm ảnh chấm lạ không được làm đổi điểm ảnh khác
        assert fit(x, y, far)[:5] == pytest.approx(fit(x, y, q))


def test_logistic_keeps_the_intercept_and_neighbours_centre():
    x, y = np.random.default_rng(0).normal(size=(200, 2)), (np.arange(200) % 10 == 0).astype(int)
    assert e.logistic(x, y, np.zeros((1, 2)), 1e4)[0] == pytest.approx(np.log(0.1 / 0.9), abs=0.1)
    x, y = np.array([[10., 1], [10, 1.2], [10, -1], [10, -1.2]]), np.array([1, 1, 0, 0])
    s = e.neighbours(x, y, np.array([[10., 3], [10, -3]]), 2)
    assert s[0] > 1.9 and s[1] < -1.9
    assert e.neighbours(x + [100, 0], y, np.array([[110., 3], [110, -3]]), 2) == pytest.approx(s)


def test_auc_averages_repeats():
    y, one = np.array([1, 0]), np.zeros((2, 2), dtype=int)
    assert e.auc_in(y, np.array([[1., 0.], [0., 1.]]), one, np.ones((1, 2)))[0] == 0.5


def tiny():
    """Hai nguồn, có tệp trùng, ảnh bị cách ly và ảnh nghi sai nhãn; mô hình giả trả cột đầu của đặc trưng và ghi lại đầu vào."""
    rng = np.random.default_rng(3)
    rows = [row(f"{i:03}", f"i{i}", str(i // 3), str(int(rng.random() < 0.4)), "ostrava" if i < 60 else "rop_vl") for i in range(120)]
    rows += [row("x0", "i0", "0", rows[0]["rop_binary"]), row("x1", "q", "0", "1", split="", status="excluded")]
    rows += [row(f"s{i}", f"s{i}", f"s{i // 2}", str(i % 3 == 0 and 1 or 0), "shenzhen", "test_external") for i in range(30)]
    ids = sorted({r["image_id"] for r in rows})
    return rows, {k: np.append(rng.normal(size=3), i) for i, k in enumerate(ids)}, ids


def test_run_matches_plain_numbers():
    rows, vec, ids = tiny()
    calls = []

    def fit(x, y, q):
        calls.append(({ids[int(v)] for v in x[:, 3]}, {ids[int(v)] for v in q[:, 3]}))
        return q[:, 0]
    flagged = {"i5", "i70"}
    out = e.run(rows, vec, flagged, {"m": fit}, 2, 40)
    m, per = out["models"]["m"], 2 * e.K + 1                       # mỗi phiên bản: 2 × 5 lần chấm chéo rồi một lần cho Shenzhen
    trained = [set().union(*(a for a, _ in calls[i * per:(i + 1) * per])) for i in range(len(e.ARMS))]
    assert [bool(flagged & t) for t in trained] == [True, True, True, True, False]
    assert all(not a & flagged for a, _ in calls[4 * per:])
    z = lambda rs: np.array([vec[r["image_id"]][0] for r in rs])                      # noqa: E731
    lab = lambda rs: np.array([int(r["rop_binary"]) for r in rs])                     # noqa: E731
    ext, data = e.external(rows), e.versions(rows)
    a, c = data["a"], data["c"]
    assert m["a"]["external"]["value"] == pytest.approx(auc(lab(ext), z(ext)))
    assert m["a"]["external"]["low"] < m["a"]["external"]["value"] < m["a"]["external"]["high"]
    assert out["arms"]["a"]["positive"] == pytest.approx(lab(a).mean()) and (len(a), len(c)) == (122, 120)
    part = lambda rs: np.array([e.folds(np.array([r["unit"] for r in rs]), np.array([r["source"] for r in rs]), lab(rs), e.K,
                                        np.random.default_rng([e.SEED, r])) for r in range(2)])      # noqa: E731

    def plain(rs, p, groups):
        """AUC đếm từng cặp, chỉ cặp cùng phần và cùng giá trị `groups`."""
        y, s, res = lab(rs), z(rs), []
        for f in p:
            won = [(s[i] > s[j]) + 0.5 * (s[i] == s[j]) for i in range(len(y)) for j in range(len(y))
                   if y[i] == 1 and y[j] == 0 and f[i] == f[j] and groups[i] == groups[j]]
            res.append(np.mean(won))
        return np.array(res)
    for arm, rs in (("a", a), ("c", c)):
        p, src = part(rs), [r["source"] for r in rs]
        every = plain(rs, p, [0] * len(rs))
        assert m[arm]["auc"]["value"] == pytest.approx(every.mean()) and m[arm]["fold_sd"] == pytest.approx(every.std())
        assert m[arm]["auc_same_source"]["value"] == pytest.approx(plain(rs, p, src).mean())
        i = [k for k, s in enumerate(src) if s == "rop_vl"]
        assert m[arm]["auc_rop_vl"]["value"] == pytest.approx(plain([rs[k] for k in i], p[:, i], [0] * len(i)).mean())
    known = {r["image_id"] for r in c}
    i = [k for k, r in enumerate(a) if r["image_id"] in known and r["image_id"] not in {q["image_id"] for q in a[:k]}]
    assert out["arms"]["a"]["common"] == len(i) == 120
    assert m["a"]["auc_common"]["value"] == pytest.approx(plain([a[k] for k in i], part(a)[:, i], [0] * len(i)).mean())
    assert m["reported_minus_external"]["a"]["value"] == pytest.approx(m["a"]["auc"]["value"] - m["a"]["external"]["value"])
