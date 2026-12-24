"""Đánh giá bỏ một nguồn (đề tài §7.2): đọc logit từ `colab/train_lodo.ipynb`, kiểm tệp, tính lại chỉ số. Chỉ cần numpy.

- Chấm: ảnh train + val của nguồn bị bỏ (mô hình chưa thấy ảnh nào của nguồn đó). CI 95 % bootstrap theo nhóm bệnh nhân.
- So với mô hình có thấy nguồn đó: xác suất out-of-fold (OOF) trên cùng ảnh train. OOF gồm 5 mô hình, mỗi phần một mô hình, thang điểm có
  thể lệch nhau, nên ngoài AUC gộp còn tính AUC chỉ trên các cặp ảnh cùng phần.
  Hiệu gồm cả phần do bỏ nguồn đó làm giảm số ảnh huấn luyện, không chỉ do khác nguồn.
- Đối chứng cho ngưỡng: cũng đặt ngưỡng 95 % trên nguồn khác nhưng cho mô hình có thấy nguồn này (OOF, mỗi phần một ngưỡng, đặt trên ảnh
  cùng phần của nguồn khác), rồi đo trên cùng ảnh train.
- Đối chứng trên val: bốn mô hình huấn luyện đủ nguồn (mã chạy trong ref/eval_protocol.json), cùng ảnh val của nguồn bị bỏ.
- "Trung bình" là trung bình xác suất bốn mô hình, chưa hiệu chỉnh nhiệt độ. Ngưỡng 95 % độ nhạy đặt trên val của các nguồn còn lại.
    python -m experiments.leave_one_out work/lake 2cfb2bfdade1 5ba015e6e057 d886f56272ae d0c4822c6167   -> work/stats/lodo/
Bốn mã sau là các lần chạy OOF.
"""
import csv
import glob
import hashlib
import json
import os
import sys

import numpy as np

from experiments.ensemble import auc, ci, draws, mix, threshold
from experiments.label_issues import DV, read

OUT = "work/stats/lodo"
SOURCES = ("rop_vl", "ostrava", "hvdropdb")
BOOT, SEED = 2000, 0
MEAN = "trung bình"


def held(lake, model, source):
    """(json, dòng của nguồn bị bỏ, dòng val của nguồn khác); dừng nếu tệp không đúng SHA256 hoặc trộn nguồn."""
    hit = glob.glob(f"{lake}/landing/_colab/kind=lodo/dv={DV}/model={model}/run=*/held={source}.json")
    if len(hit) != 1:
        raise ValueError(f"{model}, bỏ {source}: cần đúng một tệp, có {len(hit)}")
    with open(hit[0], encoding="utf-8") as f:
        info = json.load(f)
    with open(hit[0][:-4] + "csv", "rb") as f:
        b = f.read()
    if (info["held"], info["model"], info["data_version"]) != (source, model, DV):
        raise ValueError(f"{hit[0]}: json ghi nguồn, mô hình hoặc phiên bản dữ liệu khác đường dẫn")
    if hashlib.sha256(b).hexdigest() != info["csv_sha256"]:
        raise ValueError(f"{hit[0]}: csv khác SHA256 đã ghi")
    rows = sorted(csv.DictReader(b.decode().splitlines()), key=lambda r: r["image_id"])
    a, v = [r for r in rows if r["part"] == "held"], [r for r in rows if r["part"] == "val"]
    if (len(a), len(v)) != (info["n"], info["n_val"]) or len({r["image_id"] for r in rows}) != len(rows):
        raise ValueError(f"{hit[0]}: sai số dòng hoặc có ảnh lặp")
    if {r["source"] for r in a} != {source} or source in {r["source"] for r in v} or {r["split"] for r in a} - {"train", "val"} or {r["split"] for r in v} != {"val"}:
        raise ValueError(f"{hit[0]}: lẫn nguồn hoặc có ảnh test")
    if {r["split_group"] for r in a} & {r["split_group"] for r in v}:
        raise ValueError(f"{hit[0]}: nhóm bệnh nhân nằm ở cả hai phía")
    return info, a, v


def cols(rows):
    return np.array([int(r["rop_binary"]) for r in rows]), np.array([r["split_group"] for r in rows]), np.array([float(r["logit"]) for r in rows])


def auc_within(y, z, fold):
    """AUC chỉ trên các cặp (dương, âm) cùng phần."""
    won = total = 0
    for f in np.unique(fold):
        i = fold == f
        pairs = int(y[i].sum()) * int((1 - y[i]).sum())
        if pairs:
            won, total = won + auc(y[i], z[i]) * pairs, total + pairs
    return won / total if total else np.nan


def full_val(lake):
    """{mô hình: {image_id: logit}} trên val của bốn mô hình huấn luyện đủ nguồn."""
    with open("ref/eval_protocol.json", encoding="utf-8") as f:
        members = json.load(f)["members"].values()
    out = {}
    for m in members:
        with open(f"{lake}/landing/_colab/kind=checkpoint/dv={DV}/model={m['model']}/run={m['run']}/val_probs.csv", encoding="utf-8") as f:
            out[m["model"]] = {r["image_id"]: float(r["logit"]) for r in csv.DictReader(f)}
    return out


def oof_kept(rows, source):
    """{image_id: ảnh của `source` có được giữ lại để đọc không}, ngưỡng từng phần đặt trên ảnh nguồn khác cùng phần."""
    out = {}
    for f in {r["fold"] for r in rows}:
        y, _, z = cols([r for r in rows if r["fold"] == f and r["source"] != source])
        cut = threshold(y, z)
        out.update({r["image_id"]: float(r["logit"]) >= cut for r in rows if r["fold"] == f and r["source"] == source})
    return out


def evaluate(lake, runs, full=None):
    oof = dict(read(lake, r) for r in runs)                        # {mô hình: dòng OOF}
    if len(oof) != 4:
        raise ValueError("cần bốn lần chạy OOF của bốn mô hình khác nhau")
    models, out = list(oof), []
    for s in SOURCES:
        z, v, seen, keep = {}, {}, {}, None
        for m in models:
            info, a, b = held(lake, m, s)
            ids, (y, g, z[m]) = [r["image_id"] for r in a], cols(a)
            yv, _, v[m] = cols(b)
            by = {r["image_id"]: r for r in oof[m] if r["source"] == s}
            tr = np.array([r["split"] == "train" for r in a])
            if {i for i, t in zip(ids, tr) if t} != set(by) or any(int(by[i]["rop_binary"]) != k for i, k, t in zip(ids, y, tr) if t):
                raise ValueError(f"{m}, {s}: ảnh train hoặc nhãn khác bản OOF")
            now = (ids, y.tolist(), [r["image_id"] for r in b], yv.tolist())
            if keep not in (None, now):
                raise ValueError(f"{s}: các mô hình chấm khác ảnh hoặc khác nhãn")
            keep = now
            if abs(auc(y, z[m]) - info["auc"]) > 1e-9:
                raise ValueError(f"{m}, {s}: AUC tính lại khác json")
            seen[m] = np.array([float(by[i]["logit"]) for i, t in zip(ids, tr) if t])
            fold = np.array([int(by[i]["fold"]) for i, t in zip(ids, tr) if t])
        w = [1 / len(models)] * len(models)
        for d in (z, v, seen):
            d[MEAN] = mix(np.column_stack([d[m] for m in models]), w)
        device = np.array([r["device"] or "không rõ" for r in a])
        boot, boot_tr = draws(g, BOOT, SEED), draws(g[tr], BOOT, SEED)
        for m in z:
            x, h, cut = z[m], z[m] >= 0, threshold(yv, v[m])
            stats = {"auc": lambda i: auc(y[i], x[i]), "sens": lambda i: h[i][y[i] == 1].mean() if y[i].any() else np.nan,
                     "spec": lambda i: (~h[i][y[i] == 0]).mean() if (y[i] == 0).any() else np.nan,
                     "sens_cut": lambda i: (x[i] >= cut)[y[i] == 1].mean() if y[i].any() else np.nan, "skip": lambda i: (x[i] < cut).mean()}
            row = {"held": s, "model": m, "n": len(y), "pos": int(y.sum()), "groups": len(set(g)), "pos_groups": len(set(g[y == 1])), "auc_val_others": auc(yv, v[m])}
            every = np.arange(len(y))
            for k, fn in stats.items():
                row[k], row[k + "_ci"] = float(fn(every)), ci([fn(i) for i in boot])
            yt, a_, b_ = y[tr], x[tr], seen[m]
            for k, fn in (("", lambda zz, i: auc(yt[i], zz[i])), ("_within", lambda zz, i: auc_within(yt[i], zz[i], fold[i]))):
                i = np.arange(len(yt))
                row["train_auc" + k], row["oof_auc" + k] = float(fn(a_, i)), float(fn(b_, i))
                row["diff" + k], row["diff" + k + "_ci"] = row["train_auc" + k] - row["oof_auc" + k], ci([fn(a_, i) - fn(b_, i) for i in boot_tr])
            if m != MEAN:
                kept, k = oof_kept(oof[m], s), a_ >= cut
                o = np.array([kept[i] for i, t in zip(ids, tr) if t])
                row["cut_train"] = {"sens": float(k[yt == 1].mean()), "skip": float((~k).mean()), "oof_sens": float(o[yt == 1].mean()), "oof_skip": float((~o).mean())}
                if full:
                    row["val_auc"] = float(auc(y[~tr], x[~tr]))
                    row["val_auc_full"] = float(auc(y[~tr], np.array([full[m][i] for i, t in zip(ids, tr) if not t])))
            row["pos_groups_train"] = len(set(g[tr][yt == 1]))
            row["ensemble_minus"] = float(auc(y, z[MEAN]) - row["auc"])
            row["ensemble_minus_ci"] = ci([auc(y[i], z[MEAN][i]) - auc(y[i], x[i]) for i in boot])
            row["n_train"] = len(yt)
            row["by_device"] = {d: {"n": int((device == d).sum()), "pos": int(y[device == d].sum()), "auc": float(auc(y[device == d], x[device == d]))}
                                for d in sorted(set(device))}
            out.append(row)
    return out


def main(lake, *runs):
    if len(runs) != 4:
        raise SystemExit(__doc__)
    out = evaluate(lake, runs, full_val(lake))
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/lodo.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    show = lambda r, k: f"{r[k]:.3f} ({r[k + '_ci'][0]:.3f}–{r[k + '_ci'][1]:.3f})"      # noqa: E731
    for r in out:
        print(f"{r['held']:9s}{r['model'][:20]:21s} n={r['n']} dương={r['pos']} nhóm dương={r['pos_groups']} AUC {show(r, 'auc')} nhạy {show(r, 'sens')} "
              f"đặc hiệu {show(r, 'spec')} | ngưỡng 95 %: nhạy {show(r, 'sens_cut')} bỏ được {show(r, 'skip')}")
        print(f"{'':30s} train n={r['n_train']}: bỏ nguồn {r['train_auc']:.3f}, OOF {r['oof_auc']:.3f}, hiệu {show(r, 'diff')}; "
              f"cùng phần {r['train_auc_within']:.3f}, {r['oof_auc_within']:.3f}, {show(r, 'diff_within')}; trung bình hơn {show(r, 'ensemble_minus')}; AUC val nguồn khác {r['auc_val_others']:.3f}")
        if "cut_train" in r:
            c = r["cut_train"]
            print(f"{'':30s} ngưỡng từ nguồn khác, ảnh train ({r['pos_groups_train']} nhóm dương): bỏ nguồn nhạy {c['sens']:.3f} bỏ được {c['skip']:.3f}; "
                  f"OOF nhạy {c['oof_sens']:.3f} bỏ được {c['oof_skip']:.3f} | AUC val nguồn này: bỏ nguồn {r['val_auc']:.3f}, đủ nguồn {r['val_auc_full']:.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
