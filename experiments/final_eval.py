"""Đánh giá mô hình đã khóa trên test, test ngoài (Shenzhen) và FARFUM (đề tài §7.2).

Mô hình, nhiệt độ, ngưỡng và quy tắc chọn nằm ở `ref/eval_protocol.json`, commit trước khi mở test. `score` không đọc test khi tệp đó khác
bản đã commit, hoặc mã chấm có sửa đổi chưa commit. Mọi tham số khớp trên val; ở đây không khớp lại gì. `report` không ghi đè kết quả cũ.
    python -m experiments.final_eval farfum work/lake farfum_images.csv   -> work/stats/final_eval/farfum.images.csv (cần openpyxl)
    python -m experiments.final_eval score  work/lake test                -> logit từng ảnh (cần onnxruntime, torch); ngắt thì chạy tiếp
    python -m experiments.final_eval report work/lake                     -> final_eval.json, predictions.csv (chỉ cần numpy)
"""
import csv
import hashlib
import json
import os
import re
import subprocess
import sys

import numpy as np

from experiments.ensemble import apply_weighted, auc, ci, draws, scores, sigmoid

PROTOCOL = "ref/eval_protocol.json"
OUT = "work/stats/final_eval"
FARFUM = "data/raw/farfum/_meta/Dataset_Labels_v10.xlsx"
SPLITS = ("test", "test_external")
LOCKED = (PROTOCOL, "experiments/final_eval.py", "experiments/ensemble.py", "colab/export_onnx.py", "colab/train_cnn.py")
COLS = ("image_id", "split_group", "source", "device", "rop_binary", "rop_stage")
SHOWN = ("auc", "sens", "spec", "f1", "ece", "nll", "brier", "skip", "skip_sens")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def protocol(locked=True):
    """(giao thức, commit). `locked`: dừng nếu giao thức hoặc mã chấm trên đĩa khác bản đã commit."""
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, check=True).stdout.decode()  # noqa: E731
    if locked and (git("status", "--porcelain", "--", *LOCKED).strip() or not git("log", "-1", "--format=%H", "--", PROTOCOL).strip()):
        raise SystemExit(f"{', '.join(LOCKED)}: có thay đổi chưa commit, không mở test")
    with open(PROTOCOL, encoding="utf-8") as f:
        return json.load(f), {"protocol": git("log", "-1", "--format=%H", "--", PROTOCOL).strip(), "code": git("rev-parse", "HEAD").strip()}


def numeric_stages(row):
    """Số chuyên gia ghi giai đoạn bằng số. Cột giai đoạn: D, G, J, M, P (A..E)."""
    return sum(bool(re.fullmatch(r"[1-5](\.0)?", str(row[c]).strip())) for c in (3, 6, 9, 12, 15) if c < len(row))


def cmd_farfum(lake, images):
    """Ảnh FARFUM đủ số chuyên gia ghi giai đoạn. `images`: csv image_id,path,patient xuất từ MongoDB."""
    import openpyxl
    p = protocol()[0]["farfum"]
    if sha256(FARFUM) != p["labels_sha256"]:
        raise SystemExit(f"{FARFUM}: khác tệp ghi trong giao thức")
    with open(images, encoding="utf-8-sig") as f:
        ids = {os.path.splitext(r["path"])[0]: r for r in csv.DictReader(f)}
    rows = [r for r in openpyxl.load_workbook(FARFUM, read_only=True).active.iter_rows(min_row=3, values_only=True) if r[0]]
    keep = [ids[f"{r[0]}/{r[1]}"] for r in rows if numeric_stages(r) >= p["min_experts_with_numeric_stage"]]
    save("farfum", [{"image_id": r["image_id"], "split_group": r["patient"], "source": "farfum", "device": "", "rop_binary": 1, "rop_stage": ""} for r in keep])
    print(len(rows), "ảnh có nhãn, giữ", len(keep), "ảnh của", len({r["patient"] for r in keep}), "bệnh nhân")


def save(split, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/{split}.images.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["image_id"]))


def images(split):
    with open(f"{OUT}/{split}.images.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def cmd_score(lake, split, *only):
    """Logit của mọi ảnh trong `split` cho từng mô hình, mỗi mô hình một tệp; ảnh đã có thì bỏ qua."""
    p, _ = protocol(locked=split != "val")
    sys.path.insert(0, "colab")
    import export_onnx as ex
    if split == "farfum":
        base = f"{lake}/objects/silver/pv=pv-0.1"
        rows = []
        for r in images(split):
            with open(f"{base}/{r['image_id']}.png", "rb") as f:
                rows.append((f.read(), r))
    else:
        with open(f"{lake}/shards/{p['data_version']}/manifest.json", encoding="utf-8") as f:
            if json.load(f)["checksum"] != p["data_checksum"]:
                raise SystemExit("dữ liệu khác bản ghi trong giao thức")
        rows = ex.load_split(lake, p["data_version"], split)
        save(split, [{k: "" if m[k] is None else m[k] for k in COLS} for _, m in rows])
    for name, m in p["members"].items():
        if only and name not in only:
            continue
        onnx, path = f"{lake}/models/{m['model']}/{m['run']}/{m['onnx_file']}", f"{OUT}/{split}.{name}.csv"
        if sha256(onnx) != m["onnx_sha256"]:
            raise SystemExit(f"{onnx}: khác tệp ghi trong giao thức")
        done = ex.read_logits(path)
        left = [r for r in rows if (m["onnx_sha256"], r[1]["image_id"]) not in done]
        sess = ex.session(onnx, 4, m["graph_optimization"])
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            for i in range(0, len(left), 8):
                part = left[i:i + 8]
                w.writerows([m["onnx_sha256"], r[1]["image_id"], repr(float(z))] for r, z in zip(part, ex.logits(sess, part)))
                f.flush()
        print(split, name, len(rows), "ảnh, chấm mới", len(left), flush=True)


def load(p, split):
    """(ảnh, nhãn, nhóm, {cách: logit đã hiệu chỉnh}). Dừng nếu thiếu ảnh hoặc logit không hữu hạn."""
    rows, cols = images(split), []
    if len(rows) != p["counts"][split] or len({r["image_id"] for r in rows}) != len(rows):
        raise SystemExit(f"{split}: có {len(rows)} ảnh, giao thức ghi {p['counts'][split]}")
    for name, m in p["members"].items():
        with open(f"{OUT}/{split}.{name}.csv", encoding="utf-8", newline="") as f:
            text = f.read()
        z = {i: float(v) for sha, i, v in csv.reader(text[:text.rfind("\n") + 1].splitlines()) if sha == m["onnx_sha256"]}      # bỏ dòng cuối ghi dở
        miss = [r["image_id"] for r in rows if r["image_id"] not in z]
        if miss:
            raise SystemExit(f"{split}, {name}: thiếu {len(miss)} ảnh, chạy lại score")
        cols.append([z[r["image_id"]] for r in rows])
    z = np.array(cols).T
    if not np.isfinite(z).all():
        raise SystemExit(f"{split}: có logit không hữu hạn")
    return (rows, np.array([int(r["rop_binary"]) for r in rows]), np.array([r["split_group"] for r in rows]),
            {k: apply_weighted(s, z) for k, s in p["methods"].items()})


def cut(s):
    return float(np.log(s["threshold_sens95"]) - np.log1p(-s["threshold_sens95"]))


def evaluate(p, split):
    rows, y, g, z = load(p, split)
    boot = draws(g, p["bootstrap"]["n"], p["bootstrap"]["seed"])
    keep = [i for i in boot if 0 < y[i].sum() < len(i)]
    out = {"n": len(y), "pos": int(y.sum()), "groups": len(set(g)), "pos_groups": len(set(g[y == 1])), "boot_used": len(keep), "methods": {}, "subsets": []}
    sample = {}
    for k, s in p["methods"].items():
        sample[k] = [scores(y[i], z[k][i], cut(s)) for i in keep]
        out["methods"][k] = {**{a: float(b) for a, b in scores(y, z[k], cut(s)).items()},
                             **{f"{a}_ci": ci([v[a] for v in sample[k]]) for a in SHOWN}}
    a, b = p["challenger"], p["default"]
    out["diff"] = {k: [out["methods"][a][k] - out["methods"][b][k], *ci([u[k] - v[k] for u, v in zip(sample[a], sample[b])])] for k in ("auc", "nll")}
    cuts = {f"nguồn {v}": np.array([r["source"] == v for r in rows]) for v in sorted({r["source"] for r in rows})}
    cuts |= {f"thiết bị {v or 'không rõ'}": np.array([r["device"] == v for r in rows]) for v in sorted({r["device"] for r in rows})}
    cuts |= {f"giai đoạn {v}": np.array([r["rop_stage"] == v and r["rop_binary"] == "1" for r in rows]) for v in sorted({r["rop_stage"] for r in rows if r["rop_stage"] and r["rop_binary"] == "1"})}
    for name, i in cuts.items():
        for k in (b, a):
            v, h = y[i], z[k][i] >= 0
            both = min(v.sum(), (1 - v).sum()) >= p["min_class"]
            out["subsets"].append({"subset": name, "method": k, "n": int(i.sum()), "pos": int(v.sum()), "groups": len(set(g[i])), "pos_groups": len(set(g[i][v == 1])),
                                   "auc": float(auc(v, z[k][i])) if both else None,
                                   "sens": float(h[v == 1].mean()) if v.any() else None, "spec": float((~h[v == 0]).mean()) if (v == 0).any() else None,
                                   "skip": float((z[k][i] < cut(p["methods"][k])).mean()),
                                   "skip_sens": float((z[k][i][v == 1] >= cut(p["methods"][k])).mean()) if v.any() else None})
    return out, (rows, z)


def sensitivity(p, split="farfum"):
    """Nguồn chỉ có ảnh dương: độ nhạy ở ngưỡng 0,5 và ở ngưỡng "không cần đọc", CI theo bệnh nhân."""
    rows, y, g, z = load(p, split)
    if not y.all():
        raise ValueError("chỉ dùng cho nguồn toàn ảnh dương")
    boot, out = draws(g, p["bootstrap"]["n"], p["bootstrap"]["seed"]), {}
    for k, s in p["methods"].items():
        out[k] = {}
        for name, t in (("sens", 0.0), ("skip_sens", cut(s))):
            hit = z[k] >= t
            out[k][name], out[k][f"{name}_ci"] = float(hit.mean()), ci([hit[i].mean() for i in boot])
    return {"n": len(y), "groups": len(set(g)), "methods": out}, (rows, z)


def decide(p, test, external):
    """Áp dụng quy tắc đã ghi: (mô hình được chọn, có đề nghị kích hoạt không, các điều kiện)."""
    r = p["rules"]
    swap = {"test_auc_diff_ci_low": test["diff"]["auc"][1] > r["challenger_min_test_auc_diff_ci_low"],
            "external_auc_diff": external["diff"]["auc"][0] >= r["challenger_min_external_auc_diff"]}
    pick = p["challenger"] if all(swap.values()) else p["default"]
    go = {"test_auc_ci_low": test["methods"][pick]["auc_ci"][0] >= r["activate_min_test_auc_ci_low"],
          "external_auc": external["methods"][pick]["auc"] >= r["activate_min_external_auc"]}
    return {"selected": pick, "activate": all(go.values()), "challenger_checks": swap, "activate_checks": go}


def cmd_report(lake, splits=SPLITS):
    p, commit = protocol()
    if os.path.exists(f"{OUT}/final_eval.json"):
        raise SystemExit(f"{OUT}/final_eval.json đã có. Muốn chạy lại thì đổi tên thư mục, giữ cả hai lần để báo")
    test, external = splits
    res, dump = {}, []
    for s in dict.fromkeys(splits):
        res[s], got = evaluate(p, s)
        dump.append((s, got))
    res["farfum"], got = sensitivity(p)
    dump.append(("farfum", got))
    res["decision"] = decide(p, res[test], res[external])
    res["lineage"] = {"commit": commit, "protocol_sha256": sha256(PROTOCOL), "train_data": [p["data_version"], p["data_checksum"]],
                      "models": {k: m["onnx_sha256"] for k, m in p["members"].items()}, "eval_images_sha256": {s: sha256(f"{OUT}/{s}.images.csv") for s, _ in dump}}
    with open(f"{OUT}/predictions.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["split", *COLS, *(f"p_{k}" for k in p["methods"])])
        for s, (rows, z) in dump:
            w.writerows([s, *(r[c] for c in COLS), *(f"{sigmoid(z[k][i]):.8g}" for k in p["methods"])] for i, r in enumerate(rows))
    with open(f"{OUT}/final_eval.json", "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    for s in dict.fromkeys((test, external)):
        r = res[s]
        print(f"\n{s}: {r['n']} ảnh, {r['pos']} dương, {r['groups']} nhóm ({r['pos_groups']} có ảnh dương)")
        for k, m in r["methods"].items():
            print(f"  {k:24}", *(f"{a}={m[a]:.3f} ({m[a + '_ci'][0]:.3f}..{m[a + '_ci'][1]:.3f})" for a in SHOWN))
        print("  hiệu", r["diff"])
        for x in r["subsets"]:
            print("   ", {a: round(b, 3) if isinstance(b, float) else b for a, b in x.items()})
    for k in ("farfum", "decision", "lineage"):
        print(k, json.dumps(res.get(k), ensure_ascii=False))
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3 or sys.argv[1] not in ("farfum", "score", "report"):
        sys.exit(__doc__)
    {"farfum": cmd_farfum, "score": cmd_score, "report": cmd_report}[sys.argv[1]](*sys.argv[2:])
