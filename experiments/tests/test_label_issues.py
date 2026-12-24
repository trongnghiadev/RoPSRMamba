"""Cờ nghi sai nhãn: tìm đúng nhãn đã lật, recall tính nhanh khớp với lật thật, tệp đầu vào hỏng thì dừng."""
import csv
import hashlib
import json

import numpy as np
import pytest

from experiments import label_issues as li

RNG = np.random.default_rng(0)
N = 400
Y = RNG.integers(0, 2, N)
FOLD = np.arange(N) % 2
P = np.clip(np.where(Y == 1, .85, .15) + RNG.normal(0, .15, N), .001, .999)


def test_flags_wrong_labels_only():
    y = Y.copy()
    p = np.where(Y == 1, .9, .1)
    p[[3, 8]] = np.where(Y[[3, 8]] == 1, .95, .05)         # xác suất bằng đúng ngưỡng thì kết quả tùy sai số làm tròn
    y[[3, 8]] ^= 1
    now, _ = li.suspect(p, y, FOLD)
    assert np.flatnonzero(now).tolist() == [3, 8]


def test_flip_matches_really_flipping():
    _, flipped = li.suspect(P, Y, FOLD)
    for i in range(0, N, 7):
        y = Y.copy()
        y[i] ^= 1
        assert li.suspect(P, y, FOLD)[0][i] == flipped[i], i


def test_folds_have_their_own_threshold():
    y = np.array([0, 0, 1, 1] * 2)
    fold = np.repeat([0, 1], 4)
    p = np.array([.1, .7, .6, .6, .1, .7, .95, .95])        # 0,7 vượt ngưỡng lớp 1 ở phần 0 (0,6), không vượt ở phần 1 (0,95)
    assert li.suspect(p, y, fold)[0].tolist() == [False, True] + [False] * 6
    with pytest.raises(ValueError, match="quá ít"):
        li.suspect(p[:4], np.zeros(4, int), fold[:4])


def test_rule_asks_for_all_votes_when_too_many():
    assert li.rule(np.array([3] * 5 + [0] * 95), 4) == 3
    assert li.rule(np.array([3] * 6 + [0] * 94), 4) == 4


def row(i, y=0, group=None, source="a"):
    return {"image_id": f"i{i:03d}", "split_group": group or f"g{i}", "source": source, "device": "", "fold": str(i % 2), "rop_binary": str(y)}


def test_pick_limits_groups_and_keeps_controls_apart():
    rows = [row(i, 1, "big") for i in range(20)] + [row(i, i % 2) for i in range(20, 200)]
    flagged = {r["image_id"] for r in rows[:15]} | {"i020", "i021"}
    got = li.pick(rows, flagged, n=20)
    ids = [r["image_id"] for r in got]
    assert len(ids) == len(set(ids)) == 20 and ids == [r["image_id"] for r in li.pick(rows, flagged, n=20)]
    assert sum(i in flagged for i in ids) == 5 + 2
    control = [r for r in got if r["image_id"] not in flagged]
    assert all(r["split_group"] != "big" for r in control) and len({r["split_group"] for r in control}) == 13


def write_run(lake, model, run, p, rows):
    d = lake / f"landing/_colab/kind=oof/dv={li.DV}/model={model}/run={run}"
    d.mkdir(parents=True)
    for f in range(2):
        part = [{**r, "logit": float(np.log(q / (1 - q)))} for r, q in zip(rows, p) if r["fold"] == str(f)]
        with open(d / f"fold={f}.csv", "w", newline="", encoding="utf-8") as out:
            w = csv.DictWriter(out, part[0].keys())
            w.writeheader()
            w.writerows(part)
        sha = hashlib.sha256((d / f"fold={f}.csv").read_bytes()).hexdigest()
        (d / f"fold={f}.json").write_text(json.dumps({"model": model, "n": len(part), "folds": 2, "csv_sha256": sha}), encoding="utf-8")
    return d


def test_main_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(li, "OUT", str(tmp_path / "out"))
    rows = [row(i, int(Y[i])) for i in range(N)]
    p = np.where(Y == 1, .9, .1) + RNG.uniform(-.02, .02, N)
    p[5] = .99 if Y[5] else .01
    rows[5]["rop_binary"] = str(1 - Y[5])
    dirs = [write_run(tmp_path, m, m + "1", p, rows) for m in "abcd"]
    (tmp_path / "out").mkdir()
    (tmp_path / "out/exams.csv").write_text("image_id,exam,diagnosis\n" + "".join(f"i{i:03d},e{i // 10},D{Y[i]}\n" for i in range(N)), encoding="utf-8")
    out = li.main(str(tmp_path), "a1", "b1", "c1", "d1")
    assert out["votes_needed"] == 3 and out["cuts"]["tất cả"]["flagged"] == 1 and .3 < out["flip_recall"] < .8
    assert out["by_exam"]["exams"] == {"e0": {"n": 10, "flagged": 1}}
    with open(tmp_path / "out/flags.csv", encoding="utf-8") as f:
        assert [(r["image_id"], r["votes"]) for r in csv.DictReader(f)] == [("i005", "4")]

    with open(dirs[1] / "fold=0.csv", "a", encoding="utf-8") as f:
        f.write("x")
    with pytest.raises(ValueError, match="SHA256"):
        li.main(str(tmp_path), "a1", "b1")
    (dirs[2] / "fold=1.json").unlink()
    with pytest.raises(ValueError, match="thiếu phần"):
        li.main(str(tmp_path), "a1", "c1")
