"""E16: tìm như API, mức nền tính đúng, tìm gần đúng đi qua cùng bộ lọc. Vector và bệnh nhân tự đặt."""
import numpy as np
import pytest

from experiments import e16_similar as e16


def data(n=240, seed=0, orgs=("o1", "o2")):
    rng = np.random.default_rng(seed)
    v = rng.normal(size=(n, 16)).astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    return {"id": np.array([f"i{k}" for k in range(n)]), "vec": v, "org": np.array([orgs[k % len(orgs)] for k in range(n)]),
            "patient": np.array([f"p{k // 6}" for k in range(n)]), "device": np.array(["A" if k % 3 else "B" for k in range(n)]),
            "dup": np.array([""] * n), "y": rng.integers(0, 2, n)}


def angles(deg, patient, y, device=None, dup=None):
    a = np.radians(np.asarray(deg, float))
    n = len(a)
    return {"id": np.array([str(k) for k in range(n)]), "vec": np.stack([np.cos(a), np.sin(a)], 1).astype(np.float32), "org": np.array(["o"] * n),
            "patient": np.array(patient), "device": np.array(device or ["A"] * n), "dup": np.array(dup or [""] * n), "y": np.array(y)}


def test_ranking_skips_the_same_patient_and_duplicates():
    d = angles([0, 1, 5, 10, 20], ["p", "p", "q", "r", "s"], [1, 1, 1, 0, 1], dup=["g", "", "g", "", ""])
    r = e16.ranking(d, 4)
    assert r[0].tolist() == [3, 4, -1, -1]                                    # 1 cùng bệnh nhân, 2 cùng nhóm trùng
    assert r[1].tolist() == [2, 3, 4, -1]                                     # nhóm trùng rỗng không phải là một nhóm


def test_agreement_and_both_baselines():
    d = angles([0] * 6, ["p", "q", "r", "s", "t", "u"], [1, 1, 0, 0, 1, -1], device=["A", "A", "B", "B", "A", "A"])
    order = np.array([[1, 2, 5]] + [[-1] * 3] * 5)                            # chỉ ảnh 0 có ảnh lân cận
    v = e16.agreement(d, order)[1]
    assert v[0] == 0.5                                                        # ảnh 5 không có nhãn: không tính vào tỉ lệ
    assert v[1] == 2 / 4                                                      # ảnh 1–4 có nhãn, bệnh nhân khác; 1 và 4 có ROP
    assert v[2] == pytest.approx((2 / 2 + 0 / 2) / 2)                         # máy A: 1 và 4 đều có ROP; máy B: không ảnh nào
    assert v[3] == 0 and v[4] == 0 and v[5] == pytest.approx(2 / 3) and v[6] == pytest.approx(3 / 5)
    who = np.array(["p", "q", "r", "s", "t", "u"])
    w = e16.agreement(d, order, keep=who != "q")[1]                           # bỏ bệnh nhân q khỏi kho: chỉ còn ảnh 2 có nhãn
    assert w[0] == 0 and w[1] == 1 / 3 and w[2] == 0


def test_only_the_first_k_neighbours_count():
    d = angles([0] * 5, list("abcde"), [1, 0, 1, 1, 1])
    order = np.array([[1, 2, 3, 4]] + [[-1] * 4] * 4)
    assert e16.agreement(d, order, k=2)[1][0] == 0.5
    assert e16.agreement(d, order, keep=np.array([1, 0, 1, 1, 1], bool), k=2)[1][0] == 1


def test_each_patient_weighs_the_same():
    d = angles([0] * 5, ["many"] * 3 + ["one", "x"], [1, 1, 1, 1, 0])
    order = np.array([[3], [3], [3], [4], [-1]])                              # ba ảnh đúng của một người, một ảnh sai của người khác
    assert e16.agreement(d, order)[1][0] == 0.5


def test_random_vectors_give_no_lift_and_the_interval_is_wide_enough():
    got = []
    for seed in range(40):
        d = data(600, seed, orgs=("o",))
        full, half = e16.interval(d, e16.ranking(d, 40), seed=seed)
        got += [(full[c][3], half[c][3]) for c in (0, 1)]
    m, h = np.array(got).T
    assert abs(m.mean()) < 0.006 and (np.abs(m) <= h).mean() >= 0.9


def test_api_filter_after_the_index():
    d = data()
    d["patient"][:3] = ""                                                     # không biết bệnh nhân: giữ lại như API
    assert e16.after(d, 0, [-1, 0, 1, 2, 7]) == [1, 2, 7]
    assert e16.after(d, 6, [6, 7, 8, 20, 21], k=1) == [20]
    assert e16.want(d, 6) == e16.K + 3 + e16.SLACK + 1 and e16.want(d, 0) == e16.K + e16.SLACK + 1


def test_exact_stays_in_the_unit():
    d = data()
    got = e16.exact(d)(7)
    o = np.flatnonzero(d["org"] == d["org"][7])
    want = [j for j in o[np.argsort(-(d["vec"][o] @ d["vec"][7]), kind="stable")] if d["patient"][j] != d["patient"][7]][:e16.K]
    assert got == want and len(got) == e16.K


def test_larger_copy_has_new_patients_and_unit_vectors():
    d = data(60)
    x = e16.bigger(d, 3)
    assert len(x["id"]) == 180 and len(set(x["patient"])) == 3 * len(set(d["patient"]))
    assert np.allclose(np.linalg.norm(x["vec"], axis=1), 1, atol=1e-5) and np.array_equal(x["vec"][:60], d["vec"])


def test_faiss_uses_the_same_filters():
    faiss = pytest.importorskip("faiss")
    d = data(2000)
    ways, truth = e16.searches(faiss, d, e16.indexes(faiss, d["vec"])), e16.exact(d)
    for i in (0, 1, 500):
        assert ways["FAISS Flat"](i) == truth(i)
        for f in ways.values():
            got = f(i)
            assert all(d["org"][j] == d["org"][i] and d["patient"][j] != d["patient"][i] for j in got)
