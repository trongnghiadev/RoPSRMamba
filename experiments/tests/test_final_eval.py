"""Đánh giá trên test: không mở test khi giao thức chưa commit, quy tắc chọn đúng ở các biên, thiếu dự đoán thì dừng."""
import csv
import json
import subprocess

import numpy as np
import pytest

from experiments import final_eval as t

T95 = 0.3
P = {"counts": {"test": 200, "test_external": 200, "farfum": 40}, "data_version": "dv", "data_checksum": "ck", "members": {"a": {"onnx_sha256": "sa"}, "b": {"onnx_sha256": "sb"}},
     "methods": {"a": {"weights": [1, 0], "T": 2.0, "threshold_sens95": T95}, "mean": {"weights": [.5, .5], "T": 1.0, "threshold_sens95": T95}},
     "default": "a", "challenger": "mean", "bootstrap": {"n": 200, "unit": "split_group", "seed": 0}, "min_class": 10,
     "rules": {"challenger_min_test_auc_diff_ci_low": 0.0, "challenger_min_external_auc_diff": -0.01,
               "activate_min_test_auc_ci_low": 0.8, "activate_min_external_auc": 0.8}}


def res(low, auc=.9, diff=0.0, diff_low=-1.0):
    m = {"auc_ci": [low, 1], "auc": auc}
    return {"methods": {"a": m, "mean": m}, "diff": {"auc": [diff, diff_low, 1]}}


def test_rules():
    d = t.decide(P, res(.8, diff=.02, diff_low=.001), res(0, .8, diff=-.01))
    assert (d["selected"], d["activate"]) == ("mean", True)
    assert t.decide(P, res(.8, diff=.02, diff_low=0.0), res(0))["selected"] == "a"
    assert t.decide(P, res(.8, diff=.02, diff_low=.001), res(0, diff=-.011))["selected"] == "a"
    assert not t.decide(P, res(.799), res(0))["activate"]
    assert not t.decide(P, res(.9), res(0, .799))["activate"]
    test, ext = res(.9, diff=.02, diff_low=.001), res(0)                    # điều kiện kích hoạt xét mô hình được chọn, không phải mặc định
    test["methods"] = {**test["methods"], "a": {"auc_ci": [.5, 1], "auc": .6}}
    ext["methods"] = {**ext["methods"], "a": {"auc_ci": [.5, 1], "auc": .6}}
    assert t.decide(P, test, ext)["activate"]


def write(out, split, y, z, group=None):
    out.mkdir(exist_ok=True)
    t.save(split, [{"image_id": f"i{i:03d}", "split_group": group[i] if group is not None else f"g{i // 2}", "source": "x" if i % 2 else "y", "device": "",
                    "rop_binary": int(v), "rop_stage": 2 if v else ""} for i, v in enumerate(y)])
    for k, name in enumerate(("a", "b")):
        with open(out / f"{split}.{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["tệp khác", "i000", "99"])                                  # logit của tệp ONNX khác phải bị bỏ qua
            w.writerows(["s" + name, f"i{i:03d}", v] for i, v in reversed(list(enumerate(z[k]))))


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(t, "OUT", str(tmp_path / "out"))
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 200)
    z = np.stack([np.where(y == 1, 2, -2) + rng.normal(0, 2, 200), np.where(y == 1, 1, -1) + rng.normal(0, 2, 200)])
    write(tmp_path / "out", "test", y, z)
    return tmp_path / "out", y, z


def test_evaluate(data):
    out, y, z = data
    r, _ = t.evaluate(P, "test")
    a = r["methods"]["a"]
    assert (r["n"], r["pos"], r["groups"]) == (200, y.sum(), 100)
    assert a["sens"] == pytest.approx((z[0][y == 1] >= 0).mean()) and a["spec"] == pytest.approx((z[0][y == 0] < 0).mean())
    assert a["skip"] == pytest.approx((1 / (1 + np.exp(-z[0] / 2)) < T95).mean())                   # ngưỡng áp lên xác suất đã chia nhiệt độ
    assert a["nll"] == pytest.approx(np.logaddexp(0, np.where(y == 1, -z[0], z[0]) / 2).mean())
    assert a["auc_ci"][0] < a["auc"] < a["auc_ci"][1]
    p = [1 / (1 + np.exp(-v)) for v in z]
    assert r["diff"]["auc"][0] == pytest.approx(t.auc(y, (p[0] + p[1]) / 2) - t.auc(y, z[0]))
    boot = [i for i in t.draws(np.array([f"g{i // 2}" for i in range(200)]), 200, 0) if 0 < y[i].sum() < 200]
    m = (p[0] + p[1]) / 2
    assert r["diff"]["auc"][1:] == pytest.approx(t.ci([t.auc(y[i], m[i]) - t.auc(y[i], z[0][i]) for i in boot]))
    assert {s["subset"] for s in r["subsets"]} == {"nguồn x", "nguồn y", "thiết bị không rõ", "giai đoạn 2"}
    stage = next(s for s in r["subsets"] if s["subset"] == "giai đoạn 2" and s["method"] == "a")
    assert stage["auc"] is None and stage["spec"] is None and stage["sens"] == pytest.approx(a["sens"])
    assert stage["skip_sens"] == pytest.approx(a["skip_sens"]) and a["skip_sens"] == pytest.approx((p[0] >= 0)[y == 1].mean() - (1 / (1 + np.exp(-z[0] / 2)) < T95)[y == 1].mean())


def test_missing_or_bad_logit_stops(data):
    out, y, z = data
    lines = (out / "test.b.csv").read_text(encoding="utf-8").splitlines()
    (out / "test.b.csv").write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="thiếu 1 ảnh"):
        t.load(P, "test")
    (out / "test.b.csv").write_text("\n".join([*lines[:-1], "sb,i000,nan"]) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="không hữu hạn"):
        t.load(P, "test")
    (out / "test.b.csv").write_text("\n".join(lines)[:-3], encoding="utf-8")                  # dòng cuối bị cắt dở vẫn là số hợp lệ
    with pytest.raises(SystemExit, match="thiếu 1 ảnh"):
        t.load(P, "test")
    with pytest.raises(SystemExit, match="giao thức ghi 199"):
        t.load({**P, "counts": {"test": 199}}, "test")


def test_farfum_sensitivity_uses_patients(data):
    out, *_ = data
    write(out, "farfum", np.ones(40, int), np.array([[5.0] * 30 + [-9.0] * 10] * 2), group=["p1"] * 30 + ["p2"] * 10)
    r, _ = t.sensitivity(P)
    assert r["methods"]["a"]["sens"] == .75 and r["methods"]["a"]["sens_ci"] == [0, 1] and r["groups"] == 2


def test_numeric_stages():
    row = ["p", "f"] + [None] * 15
    row[3], row[6], row[9], row[12], row[15] = 2, "?", "3", None, 6
    assert t.numeric_stages(row) == 2
    assert t.numeric_stages(["p", "f", 1, 1.0, "x"]) == 1


def test_report_and_lock(data, monkeypatch):
    out, y, z = data
    repo = out.parent
    write(out, "test_external", y[::-1], z[:, ::-1])
    write(out, "farfum", np.ones(40, int), np.ones((2, 40)))
    monkeypatch.chdir(repo)
    (repo / "ref").mkdir()
    (repo / t.PROTOCOL).write_text(json.dumps(P), encoding="utf-8")
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)  # noqa: E731
    git("init")
    git("add", "ref")
    with pytest.raises((SystemExit, subprocess.CalledProcessError)):
        t.cmd_report("lake")
    git("commit", "-m", "x")
    r = t.cmd_report("lake")
    assert r["decision"]["selected"] in ("a", "mean") and len(r["lineage"]["commit"]["code"]) == 40 and r["farfum"]["n"] == 40
    with open(out / "predictions.csv", encoding="utf-8") as f:
        got = list(csv.DictReader(f))
    assert len(got) == 440 and float(got[0]["p_a"]) == pytest.approx(1 / (1 + np.exp(-z[0][0] / 2)), rel=1e-6)
    with pytest.raises(SystemExit, match="đã có"):
        t.cmd_report("lake")
    (repo / "experiments").mkdir()
    (repo / "experiments/ensemble.py").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit, match="không mở test"):
        t.cmd_score("lake", "test")
    (repo / "experiments/ensemble.py").unlink()
    (repo / t.PROTOCOL).write_text(json.dumps({**P, "min_class": 1}), encoding="utf-8")
    with pytest.raises(SystemExit, match="không mở test"):
        t.cmd_report("lake")
    with pytest.raises(SystemExit, match="không mở test"):
        t.cmd_score("lake", "test")


def test_real_protocol_is_consistent():
    with open(t.PROTOCOL, encoding="utf-8") as f:
        p = json.load(f)
    assert {p["default"], p["challenger"]} <= set(p["methods"]) and all(len(m["onnx_sha256"]) == 64 for m in p["members"].values())
    for k, s in p["methods"].items():
        assert len(s["weights"]) == len(p["members"]) and sum(s["weights"]) == pytest.approx(1) and s["T"] > 0
        if k in p["members"]:
            assert s["weights"][list(p["members"]).index(k)] == 1                    # trọng số đúng vị trí của mô hình cùng tên
