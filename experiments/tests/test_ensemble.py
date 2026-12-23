"""Kết hợp mô hình: khớp đúng tham số đã biết, cả nhóm bệnh nhân nằm một phần, ảnh không tham gia khớp cho chính nó."""
import csv
import json

import numpy as np
import pytest

from experiments import ensemble as e

RNG = np.random.default_rng(0)
Z = RNG.normal(0, 2, 4000)
Y = (RNG.random(4000) < e.sigmoid(Z)).astype(int)


def test_auc_ties_and_single_class():
    assert e.auc(np.array([0, 0, 1, 1]), np.array([.1, .4, .35, .8])) == 0.75
    assert e.auc(np.array([0, 1]), np.array([.5, .5])) == 0.5
    assert np.isnan(e.auc(np.array([1, 1]), np.array([.1, .2])))


def test_ece():
    assert e.ece(np.array([0, 1, 1, 1]), np.full(4, 0.75)) == pytest.approx(0)
    assert e.ece(np.array([0, 0, 1, 1]), np.array([0.0, 0.0, 0.5, 1.0])) == pytest.approx(0.125)


def test_temperature_recovers_known_scale_and_is_vectorized():
    a = e.fit_scale(np.stack([3 * Z, 0.5 * Z]), Y)
    assert a == pytest.approx([1 / 3, 2], rel=0.1)
    s = e.fit_fixed([1.0])(3 * Z[:, None], Y)
    q = e.apply_weighted(s, 3 * Z[:, None])
    assert s["T"] == pytest.approx(3, rel=0.1)
    assert e.ece(Y, e.sigmoid(q)) < e.ece(Y, e.sigmoid(3 * Z)) and e.nll(Y, q) < e.nll(Y, 3 * Z)


def test_mix_is_mean_probability_and_keeps_extreme_ranks():
    z = RNG.normal(0, 3, (50, 3))
    w = np.array([[0.2, 0.3, 0.5], [1, 0, 0]])
    assert e.sigmoid(e.mix(z, w)) == pytest.approx(w @ e.sigmoid(z).T)
    assert e.mix(z, w[1]) == pytest.approx(z[:, 0])
    far = np.array([[-90.0], [-50.0], [-20.0], [20.0], [50.0], [90.0]])
    assert e.mix(far, [1.0]) == pytest.approx(far[:, 0])          # không đồng hạng ở hai đầu
    assert e.nll(np.array([1]), np.array([-90.0])) == pytest.approx(90)


def test_logistic_recovers_coefficients():
    x = RNG.normal(size=(20000, 2))
    y = (RNG.random(20000) < e.sigmoid(0.5 + 2 * x[:, 0] - x[:, 1])).astype(int)
    assert e.fit_logistic(x, y) == pytest.approx([0.5, 2, -1], abs=0.1)


def test_weighted_picks_the_informative_model():
    s = e.fit_weighted(np.column_stack([Z, RNG.normal(0, 2, len(Z))]), Y)
    assert s["weights"][0] >= 0.9
    assert len(e.simplex(4)) == 286 and np.allclose(e.simplex(4).sum(1), 1)


def test_threshold_keeps_sensitivity():
    p = np.arange(100) / 100
    y = np.ones(100, int)
    assert e.threshold(y, p) == 0.05
    for n in (1, 7, 19, 20, 21, 335):
        p = RNG.random(n)
        assert (p >= e.threshold(np.ones(n, int), p)).mean() >= 0.95


def data(n=200):
    groups = np.array([f"g{i // 4}" for i in range(n)])
    source = np.where(np.arange(n) < 120, "a", "b")
    y = (np.arange(n) // 4 % 5 == 0).astype(int)
    return groups, source, y


def test_folds_keep_groups_together_and_spread_positives():
    groups, source, y = data()
    f = e.folds(groups, source, y, 5, np.random.default_rng(1))
    assert all(len(set(f[groups == g])) == 1 for g in set(groups))
    assert all(y[f == k].sum() == 8 for k in range(5))


def test_cross_fit_never_uses_the_image_itself():
    """Logit và ngưỡng của một nhóm phải bằng kết quả khớp chỉ trên các phần khác."""
    groups, source, y = data()
    z = np.random.default_rng(2).normal(0, 3, (len(y), 2))
    ways, own = e.methods(["m1", "m2"]), groups == "g0"
    fold = e.folds(groups, source, y, 5, np.random.default_rng([0, 0]))
    out, cut = e.cross_fit(z, y, groups, source, ways, repeats=1)
    held = fold == fold[0]
    for m, (fit, apply) in ways.items():
        s = fit(z[~held], y[~held])
        assert out[m][0, own] == pytest.approx(apply(s, z[own]))
        assert cut[m][0, own] == pytest.approx(e.threshold(y[~held], apply(s, z[~held])))


def write(root, model, run, rows, checksum="c"):
    d = root / f"landing/_colab/kind=checkpoint/dv={e.DV}/model={model}/run={run}"
    d.mkdir(parents=True)
    (d / "metrics.json").write_text(json.dumps({"model": model, "run": run, "best_epoch": 1, "best_pt_sha256": "x", "data_checksum": checksum}))
    with open(d / "val_probs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["image_id", "split_group", "source", "device", "rop_binary", "logit"])
        w.writeheader()
        w.writerows(rows)


def test_load_aligns_rows_and_rejects_mismatch(tmp_path):
    rows = [{"image_id": f"i{k}", "split_group": "g", "source": "a", "device": "", "rop_binary": k % 2, "logit": k} for k in range(4)]
    write(tmp_path, "m1.x", "r1", rows)
    write(tmp_path, "m2.x", "r2", rows[::-1])
    write(tmp_path, "m3.x", "r3", [{**r, "rop_binary": 1} for r in rows])
    write(tmp_path, "m4.x", "r4", rows, checksum="khac")
    names, _, _, z, y, *_ = e.load(str(tmp_path), ["r1", "r2"])
    assert names == ["m1", "m2"] and np.array_equal(z[:, 0], z[:, 1]) and y.tolist() == [0, 1, 0, 1]
    for bad in (["r1", "r3"], ["r1", "r4"], ["r1", "r1"]):
        with pytest.raises(ValueError):
            e.load(str(tmp_path), bad)
