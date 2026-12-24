"""Bỏ một nguồn: nguồn bị bỏ không ảnh hưởng tới huấn luyện, chọn epoch; nhóm bệnh nhân không nằm hai phía."""
import ast
import json
import os
import sys

import pytest

torch = pytest.importorskip("torch")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.dirname(os.path.abspath(__file__))]
import lodo  # noqa: E402
import oof  # noqa: E402
import train_cnn as tcnn  # noqa: E402
from test_train_cnn import CFG, NORM, TRAIN, VAL, net  # noqa: E402


def tagged(rows):
    """Nguồn theo thứ tự nhóm, để mỗi nguồn có đủ hai lớp; mỗi nhóm một nguồn."""
    names = sorted({m["split_group"] for _, m in rows})
    return [(d, {**m, "source": "ab"[names.index(m["split_group"]) % 2]}) for d, m in rows]


T, V = tagged(TRAIN), tagged(VAL)


def go(train, val, source="b"):
    return lodo.run(net(), train, val, source, 2, CFG, NORM, oof.Checkpoint(lambda: None, lambda b: None, 2), workers=0, log=lambda s: None)


def test_split_removes_source_everywhere():
    a, b, held = lodo.split(T, V, "b")
    assert {m["source"] for _, m in a + b} == {"a"} and {m["source"] for _, m in held} == {"b"}
    assert len(a) + len(b) + len(held) == len(T) + len(V) and {m["split"] for _, m in held} == {"train", "val"}
    with pytest.raises(ValueError, match="không có ảnh"):
        lodo.split(T, V, "c")
    g = next(m["split_group"] for _, m in T if m["source"] == "a")
    with pytest.raises(ValueError, match="cả b và nguồn khác"):
        lodo.split(T, [*V, (V[0][0], {**V[0][1], "source": "b", "split_group": g})], "b")


def test_held_labels_change_nothing_but_the_score():
    flip = [[(d, {**m, "rop_binary": 1 - m["rop_binary"]}) if m["source"] == "b" else (d, m) for d, m in rows] for rows in (T, V)]
    (ia, pa), (ib, pb) = go(T, V), go(*flip)
    assert [r["logit"] for r in pa] == [r["logit"] for r in pb]
    assert [{**h, "seconds": 0} for h in ia["history"]] == [{**h, "seconds": 0} for h in ib["history"]]
    assert ia["auc"] == pytest.approx(1 - ib["auc"])


def test_rows_and_info():
    info, preds = go(T, V)
    held = [r for r in preds if r["part"] == "held"]
    val = [r for r in preds if r["part"] == "val"]
    assert {r["source"] for r in held} == {"b"} and {r["source"] for r in val} == {"a"} and {r["split"] for r in held} == {"train", "val"}
    assert (info["held"], info["n"], info["n_val"]) == ("b", len(held), len(val)) and info["n_train"] == sum(m["source"] == "a" for _, m in T)
    assert info["best_val_auc"] == pytest.approx(tcnn.auc([r["rop_binary"] for r in val], [r["logit"] for r in val]))
    assert info["auc"] == pytest.approx(tcnn.auc([r["rop_binary"] for r in held], [r["logit"] for r in held]))
    assert len({r["image_id"] for r in preds}) == len(preds) and info["pos_groups"] == len({r["split_group"] for r in held if r["rop_binary"]})


def test_notebook_up_to_date():
    with open(os.path.join(HERE, "train_lodo.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]) for c in json.load(f)["cells"]]
    for name in ("train_cnn.py", "oof.py", "lodo.py"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            assert f"%%writefile {name}\n" + f.read() in cells, f"chạy lại python colab/make_lodo_nb.py ({name})"
    for name, want in (("make_lodo_nb.py", {"INTRO", "LODO_CFG", "TRAIN", "SHOW"}), ("make_train_nb.py", {"CFG", "INSTALL", "SETUP", "FETCH"})):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:        # đọc hằng chuỗi, không import: CI không cài nbformat
            text = {n.targets[0].id: n.value.value for n in ast.parse(f.read()).body
                    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)}
        assert want <= set(text)
        for k in want:
            assert text[k] in cells, f"chạy lại python colab/make_lodo_nb.py ({name}: {k})"
