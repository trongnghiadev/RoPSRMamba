"""Out-of-fold: nhóm bệnh nhân không bị tách, phần được chấm không ảnh hưởng tới mô hình chấm nó, chạy tiếp không nhầm phần."""
import ast
import json
import os
import sys
from collections import Counter

import numpy as np
import pytest

torch = pytest.importorskip("torch")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.dirname(os.path.abspath(__file__))]
import oof  # noqa: E402
from test_train_cnn import CFG, NORM, TRAIN, VAL, net  # noqa: E402


class Memory:
    data = None

    def get(self):
        return self.data

    def put(self, b):
        self.data = b


def meta(n_pos=11, n_neg=30):
    return [(b"", {"image_id": f"{g}-{i}", "split_group": f"g{g:02}", "source": "ab"[g % 2], "rop_binary": int(g < n_pos and i > 0)})
            for g in range(n_pos + n_neg) for i in range(1 + g % 4 + (g < n_pos))]


def test_assign_keeps_groups_spreads_positives_ignores_order():
    rows = meta()
    f = oof.assign(rows, 5)
    by = {m["image_id"]: k for (_, m), k in zip(rows, f)}
    group = {}
    for (_, m), k in zip(rows, f):
        assert group.setdefault(m["split_group"], k) == k
    pos = Counter(group[g] for g in {m["split_group"] for _, m in rows if m["rop_binary"]})
    assert set(f) == set(range(5)) and max(pos.values()) - min(pos.values()) <= 1 and len(pos) == 5
    back = rows[::-1]
    assert {m["image_id"]: k for (_, m), k in zip(back, oof.assign(back, 5))} == by
    assert not np.array_equal(f, oof.assign(rows, 5, seed=1))


def fold_run(rows, f, store=None, every=0):
    c = oof.Checkpoint(*((store.get, store.put) if store else (lambda: None, lambda b: None)), f, every)
    return oof.run_fold(net(), rows, VAL, oof.assign(TRAIN, 3), f, CFG, NORM, c, workers=0, log=lambda s: None)


def test_held_labels_do_not_change_their_predictions():
    fold = oof.assign(TRAIN, 3)
    flipped = [(d, {**m, "rop_binary": 1 - m["rop_binary"]}) if k == 1 else (d, m) for (d, m), k in zip(TRAIN, fold)]
    a, b = fold_run(TRAIN, 1), fold_run(flipped, 1)
    assert [r["logit"] for r in a[2]] == [r["logit"] for r in b[2]]
    assert a[1]["n"] == (fold == 1).sum() == len(a[2]) and a[1]["n_train"] == (fold != 1).sum()
    assert {r["image_id"] for r in a[2]} == {m["image_id"] for (_, m), k in zip(TRAIN, fold) if k == 1}
    assert a[1]["auc"] == pytest.approx(1 - b[1]["auc"])


def test_all_folds_cover_train_once():
    preds = [r for f in range(3) for r in fold_run(TRAIN, f)[2]]
    oof.check_complete(TRAIN, preds)
    for bad in (preds[1:], preds + preds[:1], [{**preds[0], "rop_binary": 1 - preds[0]["rop_binary"]}, *preds[1:]]):
        with pytest.raises(ValueError):
            oof.check_complete(TRAIN, bad)


def test_checkpoint_of_another_fold_is_ignored():
    s = Memory()
    fold_run(TRAIN, 0, s)
    assert s.data[0] == 0 and oof.Checkpoint(s.get, s.put, 0).load() == s.data[33:]
    assert oof.Checkpoint(s.get, s.put, 1).load() is None
    whole = s.data
    for s.data in (whole[:len(whole) // 2], whole[:-1], bytes(len(whole)), b"", None):        # chép dở, toàn byte 0, rỗng, chưa có
        assert oof.Checkpoint(s.get, s.put, 0).load() is None
    s.data = whole
    assert fold_run(TRAIN, 1, s)[2] == fold_run(TRAIN, 1)[2]


def test_resume_gives_same_predictions():
    s, saves = Memory(), []

    def put(b):
        saves.append(b)
        s.data = b
        if len(saves) == 2:
            raise KeyboardInterrupt
    fold = oof.assign(TRAIN, 3)
    with pytest.raises(KeyboardInterrupt):
        oof.run_fold(net(), TRAIN, VAL, fold, 2, CFG, NORM, oof.Checkpoint(s.get, put, 2, 0), workers=0, log=lambda m: None)
    assert fold_run(TRAIN, 2, s)[2] == fold_run(TRAIN, 2)[2]


def test_checkpoint_is_throttled():
    now, s = [0], []
    c = oof.Checkpoint(lambda: None, s.append, 3, every=600, clock=lambda: now[0])
    for t in (100, 599, 600, 900, 1199, 1250):
        now[0] = t
        c.save(str(t).encode())
    assert [(b[0], b[33:]) for b in s] == [(3, b"600"), (3, b"1250")]


def test_split_group_on_both_sides_is_refused():
    fold = oof.assign(TRAIN, 3)
    fold[0] = (fold[0] + 1) % 3
    with pytest.raises(ValueError, match="cả hai phía"):
        oof.run_fold(net(), TRAIN, VAL, fold, fold[0], CFG, NORM, oof.Checkpoint(lambda: None, lambda b: None, 0), workers=0)


def test_notebook_up_to_date():
    with open(os.path.join(HERE, "train_oof.ipynb"), encoding="utf-8") as f:
        cells = ["".join(c["source"]) for c in json.load(f)["cells"]]
    for name in ("train_cnn.py", "oof.py"):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            assert f"%%writefile {name}\n" + f.read() in cells, f"chạy lại python colab/make_oof_nb.py ({name})"
    for name, want in (("make_oof_nb.py", {"INTRO", "OOF_CFG", "TRAIN", "SHOW"}), ("make_train_nb.py", {"CFG", "INSTALL", "SETUP", "FETCH"})):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:        # đọc hằng chuỗi, không import: CI không cài nbformat
            text = {n.targets[0].id: n.value.value for n in ast.parse(f.read()).body
                    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)}
        assert want <= set(text)
        for k in want:
            assert text[k] in cells, f"chạy lại python colab/make_oof_nb.py ({name}: {k})"
