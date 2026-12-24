"""Đánh giá bỏ một nguồn: từ chối tệp sai, so đúng ảnh với OOF, AUC trong cùng phần."""
import csv
import hashlib
import io
import json
import shutil

import numpy as np
import pytest

from experiments import leave_one_out as lo
from experiments.ensemble import auc


def put(path, rows, **info):
    s = io.StringIO()
    w = csv.DictWriter(s, list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    b = s.getvalue().encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".csv").write_bytes(b)
    path.with_suffix(".json").write_text(json.dumps({"csv_sha256": hashlib.sha256(b).hexdigest(), **info}), encoding="utf-8")


def make(root, change=None):
    """Ba nguồn, mỗi nguồn 40 ảnh train và 10 ảnh val, bốn mô hình."""
    r = np.random.default_rng(0)
    img = [{"image_id": f"{s}{i:02d}", "split": "train" if i < 40 else "val", "split_group": f"g_{s}_{i // 2}", "source": s, "device": "",
            "rop_binary": int(i % 4 < 2)} for s in lo.SOURCES for i in range(50)]
    base = root / "landing/_colab"
    for k in range(4):
        score = {x["image_id"]: float(r.normal(2 * x["rop_binary"], 1)) for x in img}
        train = [x for x in img if x["split"] == "train"]
        for f in range(2):
            part = [{**{c: x[c] for c in ("image_id", "split_group", "source", "device", "rop_binary")}, "fold": f, "logit": score[x["image_id"]] + 5 * f}
                    for x in train if int(x["split_group"].split("_")[-1]) // 2 % 2 == f]
            put(base / f"kind=oof/dv={lo.DV}/model=m{k}/run=r{k}/fold={f}", part, n=len(part), folds=2, model=f"m{k}")
        for s in lo.SOURCES:
            rows = [{"part": "held" if x["source"] == s else "val", **x, "logit": score[x["image_id"]] - 1} for x in img if x["source"] == s or x["split"] == "val"]
            if change and (k, s) == (1, "ostrava"):
                rows = change(rows)
            h = [x for x in rows if x["part"] == "held"]
            put(base / f"kind=lodo/dv={lo.DV}/model=m{k}/run=x{k}/held={s}", rows, n=len(h), n_val=len(rows) - len(h), held=s, model=f"m{k}", data_version=lo.DV,
                auc=float(auc(np.array([x["rop_binary"] for x in h]), np.array([x["logit"] for x in h]))))
    return str(root)


RUNS = [f"r{k}" for k in range(4)]


@pytest.fixture(autouse=True)
def few_draws(monkeypatch):
    monkeypatch.setattr(lo, "BOOT", 30)


def test_same_scores_give_no_difference_within_folds(tmp_path):
    out = lo.evaluate(make(tmp_path), RUNS)
    assert len(out) == 3 * 5 and {r["n"] for r in out} == {50} and {r["n_train"] for r in out} == {40}
    one = [r for r in out if r["model"] == "m0"]
    assert all(r["diff_within"] == pytest.approx(0) for r in one)              # logit chỉ lệch hằng số giữa các phần
    assert all(r["ensemble_minus"] == 0 for r in out if r["model"] == lo.MEAN)
    assert any(abs(r["diff"]) > 0.02 for r in one)                             # AUC gộp thì bị thang điểm các phần làm lệch


def wrong_label(rows):
    i = next(k for k, x in enumerate(rows) if x["part"] == "held")
    return [*rows[:i], {**rows[i], "rop_binary": 1 - rows[i]["rop_binary"]}, *rows[i + 1:]]


@pytest.mark.parametrize("change, message", [
    (wrong_label, "nhãn khác"),
    (lambda rows: [{**x, "split": "test"} if x["split"] == "val" else x for x in rows], "ảnh test"),
    (lambda rows: [{**x, "source": "ostrava"} for x in rows], "lẫn nguồn"),
    (lambda rows: [{**x, "split_group": "g"} for x in rows], "cả hai phía"),
    (lambda rows: [x for x in rows if x["image_id"] != "ostrava00"], "ảnh train"),
    (lambda rows: rows[1:], "khác ảnh"),
    (lambda rows: [*rows, rows[0]], "ảnh lặp"),
    (lambda rows: [{**x, "source": "khac"} if x["part"] == "held" else x for x in rows], "lẫn nguồn"),
    (lambda rows: [{**x, "split": "train"} if x["part"] == "val" else x for x in rows], "lẫn nguồn"),
])
def test_bad_files_are_refused(tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        lo.evaluate(make(tmp_path, change), RUNS)


def test_changed_csv_is_refused(tmp_path):
    lake = make(tmp_path)
    f = next(tmp_path.rglob("held=rop_vl.csv"))
    f.write_bytes(f.read_bytes() + b"x")
    with pytest.raises(ValueError, match="SHA256"):
        lo.evaluate(lake, RUNS)


def test_auc_within_only_uses_pairs_in_a_fold():
    y, fold = np.array([0, 1, 0, 1]), np.array([0, 0, 1, 1])
    assert lo.auc_within(y, np.array([5.0, 6, 0, 1]), fold) == 1 and auc(y, np.array([5.0, 6, 0, 1])) == 0.75
    assert np.isnan(lo.auc_within(np.array([0, 1]), np.array([0.0, 1]), np.array([0, 1])))


@pytest.mark.parametrize("key, value, message", [("auc", 0.5, "AUC tính lại"), ("held", "ostrava", "khác đường dẫn"), ("n", 3, "sai số dòng")])
def test_json_that_disagrees_is_refused(tmp_path, key, value, message):
    lake = make(tmp_path)
    f = next(tmp_path.rglob("held=rop_vl.json"))
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), key: value}), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        lo.evaluate(lake, RUNS)


def test_runs_must_be_unique(tmp_path):
    lake = make(tmp_path)
    with pytest.raises(ValueError, match="bốn mô hình"):
        lo.evaluate(lake, ["r0", "r0", "r1", "r2"])
    d = next(tmp_path.rglob("run=x0"))
    shutil.copytree(d, d.with_name("run=again"))
    with pytest.raises(ValueError, match="đúng một tệp"):
        lo.evaluate(lake, RUNS)


def test_numbers_match_a_slow_calculation(tmp_path, monkeypatch):
    """Tính lại từng số bằng vòng lặp, từ tệp, không dùng hàm của mô-đun."""
    seen = []
    real = lo.draws
    monkeypatch.setattr(lo, "draws", lambda g, *a: seen.append(list(g)) or real(g, *a))
    lake = make(tmp_path)
    out = {(r["held"], r["model"]): r for r in lo.evaluate(lake, RUNS)}
    assert seen[0][0].startswith("g_") and len(seen[0]) == 50 and len(seen[1]) == 40       # lấy mẫu lại theo nhóm bệnh nhân

    def table(pattern):
        return [x for f in sorted(tmp_path.rglob(pattern)) for x in csv.DictReader(f.read_text(encoding="utf-8").splitlines())]

    def pairs(p, n):
        return np.mean([(a > b) + (a == b) / 2 for a in p for b in n])

    prob = {}
    for k in range(4):
        rows, r = table(f"model=m{k}/run=x{k}/held=ostrava.csv"), out["ostrava", f"m{k}"]
        h, v = [x for x in rows if x["part"] == "held"], [x for x in rows if x["part"] == "val"]
        pos, neg = ([float(x["logit"]) for x in h if x["rop_binary"] == c] for c in "10")
        ref = sorted(float(x["logit"]) for x in v if x["rop_binary"] == "1")
        cut = max(c for c in ref if np.mean([z >= c for z in ref]) >= 0.95)
        assert r["auc"] == pytest.approx(pairs(pos, neg))
        assert (r["sens"], r["spec"]) == pytest.approx((np.mean([z >= 0 for z in pos]), np.mean([z < 0 for z in neg])))
        assert (r["sens_cut"], r["skip"]) == pytest.approx((np.mean([z >= cut for z in pos]), np.mean([z < cut for z in pos + neg])))
        old = {x["image_id"]: x for x in table(f"model=m{k}/run=r{k}/*.csv") if x["source"] == "ostrava"}
        tr = [x for x in h if x["split"] == "train"]
        a, b = (pairs([z(x) for x in tr if x["rop_binary"] == "1"], [z(x) for x in tr if x["rop_binary"] == "0"])
                for z in (lambda x: float(x["logit"]), lambda x: float(old[x["image_id"]]["logit"])))
        assert r["diff"] == pytest.approx(a - b) and r["diff_ci"][0] <= r["diff"] <= r["diff_ci"][1]
        # OOF ở đây là cùng điểm, chỉ lệch hằng số theo phần
        assert 0 <= r["cut_train"]["oof_skip"] <= 1 and r["cut_train"]["sens"] == pytest.approx(np.mean([float(x["logit"]) >= cut for x in tr if x["rop_binary"] == "1"]))
        prob[k] = {x["image_id"]: 1 / (1 + np.exp(-float(x["logit"]))) for x in h}
    mean = {i: np.mean([prob[k][i] for k in prob]) for i in prob[0]}
    top = pairs([mean[x["image_id"]] for x in h if x["rop_binary"] == "1"], [mean[x["image_id"]] for x in h if x["rop_binary"] == "0"])
    assert out["ostrava", lo.MEAN]["auc"] == pytest.approx(top)
    assert out["ostrava", "m0"]["ensemble_minus"] == pytest.approx(top - out["ostrava", "m0"]["auc"])


def test_out_of_fold_control_sets_one_cut_per_fold_on_other_sources():
    rows = [{"image_id": f"{s}{f}{i}", "source": s, "fold": str(f), "split_group": "g", "rop_binary": str(int(i > 0)), "logit": str(10 * f + z)}
            for f in (0, 1) for s, zs in (("a", (0, 3, 4)), ("b", (0, 2.9, 3))) for i, z in enumerate(zs)]
    kept = lo.oof_kept(rows, "b")
    assert kept == {"b00": False, "b01": False, "b02": True, "b10": False, "b11": False, "b12": True}
