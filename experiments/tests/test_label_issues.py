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


def test_pick_limits_groups_and_matches_controls():
    rows = [row(i, 1, "big") for i in range(40)] + [row(i, i % 2, source="ab"[i % 3 == 0]) for i in range(40, 200)]
    flagged = {r["image_id"] for r in rows[:15]} | {"i040", "i043"}                     # i040: a/0, i043: a/1
    got = li.pick(rows, flagged, n=21)
    ids = [r["image_id"] for r in got]
    assert len(ids) == len(set(ids)) == 21 and ids == [r["image_id"] for r in li.pick(rows, flagged, n=21)]
    on = [i in flagged for i in ids]
    assert sum(on) == 5 + 2 and on != sorted(on, reverse=True)                          # trộn lẫn, thứ tự không lộ ảnh bị cờ
    control = [r for r in got if r["image_id"] not in flagged]
    assert {r["source"] for r in control} == {"a"} and sum(r["rop_binary"] == "1" for r in control) == 12
    assert max(li.collections.Counter(r["split_group"] for r in control).values()) == 1


def test_pick_takes_controls_from_flagged_group_when_it_is_the_only_one():
    rows = [row(i, 1, "big") for i in range(40)] + [row(i) for i in range(40, 60)]
    got = li.pick(rows, {f"i{i:03d}" for i in range(15)}, n=20)
    assert len(got) == 10 and {r["split_group"] for r in got} == {"big"}                # 5 cờ + 5 đối chứng, không bù bằng ảnh khác loại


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
        li.main(str(tmp_path), "a1", "b1", "c1")
    (dirs[2] / "fold=1.json").unlink()
    with pytest.raises(ValueError, match="thiếu phần"):
        li.main(str(tmp_path), "a1", "c1", "d1")
    for f in dirs[2].iterdir():
        f.unlink()
    with pytest.raises(ValueError, match="thiếu phần"):
        li.read(str(tmp_path), "c1")


def test_main_needs_votes_from_different_aligned_models(tmp_path, monkeypatch):
    monkeypatch.setattr(li, "OUT", str(tmp_path / "out"))
    rows = [row(i, int(Y[i]), "big" if i < 60 else None) for i in range(N)]
    sure = np.where(Y == 1, .9, .1) + RNG.uniform(-.02, .02, N)
    write_run(tmp_path, "a", "a1", sure, rows)
    bad = sure.copy()
    bad[[7, 90]] = np.where(Y[[7, 90]] == 1, [.01, .02], [.99, .98])                     # ba mô hình cùng chắc là nhãn sai
    for m in "bcd":
        k = -1 if m == "b" else 1                       # b ghi ngược thứ tự: phải xếp lại theo image_id
        write_run(tmp_path, m, m + "1", bad[::k], rows[::k])
    out = li.main(str(tmp_path), "a1", "b1", "c1", "d1")
    with open(tmp_path / "out/flags.csv", encoding="utf-8") as f:
        flags = list(csv.DictReader(f))
    assert [(r["image_id"], r["votes"], r["largest_group"]) for r in flags] == [("i007", "3", "1"), ("i090", "3", "0")]
    assert float(flags[0]["p_given"]) < float(flags[1]["p_given"]) < .3
    p = [np.where(r == 0, bad, sure) for r in (1, 0, 0, 0)]
    caught = sum(li.suspect(q, Y, FOLD)[1].astype(int) for q in p) >= 3
    assert out["flip_recall"] == pytest.approx(caught.mean()) and out["by_exam"] is None
    with pytest.raises(ValueError, match="mô hình khác nhau"):
        li.main(str(tmp_path), "a1", "b1")
    with pytest.raises(ValueError, match="mô hình khác nhau"):
        li.main(str(tmp_path), "a1", "a1", "a1")
    write_run(tmp_path, "e", "e1", sure, [{**r, "rop_binary": "0"} if r["image_id"] == "i009" else {**r, "device": "x"} for r in rows])
    with pytest.raises(ValueError, match="danh sách ảnh"):
        li.main(str(tmp_path), "a1", "b1", "e1")
    d = write_run(tmp_path, "g", "g1", sure, rows)
    info = json.loads((d / "fold=0.json").read_text(encoding="utf-8"))
    (d / "fold=0.json").write_text(json.dumps({**info, "n": 3}), encoding="utf-8")
    with pytest.raises(ValueError, match="json ghi 3"):
        li.read(str(tmp_path), "g1")


def test_flip_leaves_own_image_out_of_threshold():
    y, p = np.array([1, 1, 1, 0, 0]), np.array([.9, .6, .6, .1, .1])
    assert li.suspect(p, y, np.zeros(5))[1].tolist()[:3] == [True, False, False]
    y, p = np.array([1, 1, 0, 0]), np.array([.9, .9 - 1e-3, .1, .2])
    assert li.suspect(p, y, np.zeros(4))[1].tolist() == [True, False, True, False]


def test_sheet_shows_images_without_labels(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    monkeypatch.setattr(li, "OUT", str(tmp_path / "out"))
    rows = [row(i, int(Y[i]), source="nguon") for i in range(N)]
    for m in "abc":
        write_run(tmp_path, m, m + "1", np.where(Y == 1, .9, .1) + RNG.uniform(-.02, .02, N), rows)
    li.main(str(tmp_path), "a1", "b1", "c1")
    with open(tmp_path / "out/flags.csv", "a", encoding="utf-8") as f:
        f.write(",".join(rows[0][k] for k in li.KEYS) + ",3,0.1,0\n")
    (tmp_path / "objects/silver/x").mkdir(parents=True)
    for r in rows:
        cv2.imwrite(str(tmp_path / f"objects/silver/x/{r['image_id']}.png"), np.zeros((4, 4, 3), np.uint8))
    li.sheet(str(tmp_path))
    page = (tmp_path / "out/sheet.html").read_text(encoding="utf-8")
    assert page.count('class="p"') == 50 and "i000" in page
    assert "nguon" not in page and "rop_binary" not in page and "split_group" not in page and "@" not in page.split("<body>")[1].split("<img")[0]
