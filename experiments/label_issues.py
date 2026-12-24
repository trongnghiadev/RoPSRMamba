"""Tìm ảnh train nghi sai nhãn từ xác suất out-of-fold (đề tài §6.12). Chỉ cần numpy.

Confident learning (Northcutt 2021), tính riêng từng mô hình và từng phần vì mỗi phần do một mô hình khác chấm: ngưỡng của mỗi lớp là
xác suất trung bình của lớp đó trên các ảnh mang nhãn đó. Mô hình bỏ phiếu "nghi" khi xác suất của lớp kia đạt ngưỡng lớp kia và lớn
hơn xác suất của nhãn đang gán. Ảnh bị cờ khi đủ số phiếu. Chỉ đánh cờ, không đổi nhãn.
    python -m experiments.label_issues work/lake 2cfb2bfdade1 5ba015e6e057 d886f56272ae d0c4822c6167   -> work/stats/label_issues/
    python -m experiments.label_issues sheet work/lake      -> work/stats/label_issues/sheet.html (cần opencv; có ảnh bệnh nhân, không commit)

Nếu có `work/stats/label_issues/exams.csv` (image_id,exam,diagnosis; lệnh xuất ở experiments/README.md) thì đếm thêm cờ theo lượt khám:
nhãn Ostrava gán cho cả lượt khám, nên ảnh không chụp trúng tổn thương vẫn mang nhãn có ROP và cũng bị cờ.
"""
import base64
import collections
import csv
import glob
import hashlib
import itertools
import json
import os
import sys

import numpy as np

from experiments.ensemble import auc, sigmoid

DV = "dv-20261222-3"
OUT = "work/stats/label_issues"
SHEET, PER_GROUP, SEED = 50, 5, 20261224    # số ảnh xem tay, tối đa mỗi nhóm bệnh nhân, seed
VOTES, MAX_RATE = 3, 0.05               # số phiếu mặc định; quá MAX_RATE ảnh bị cờ thì đòi đủ mọi mô hình
KEYS = ("image_id", "split_group", "source", "device", "fold", "rop_binary")


def read(lake, run):
    """(tên mô hình, các dòng) của một lần chạy OOF, xếp theo image_id. Mỗi csv phải đúng SHA256 ghi trong json."""
    hit = glob.glob(f"{lake}/landing/_colab/kind=oof/dv={DV}/model=*/run={run}")
    if len(hit) != 1:
        raise ValueError(f"run {run}: cần đúng một thư mục, có {len(hit)}")
    rows, name = [], None
    infos = sorted(glob.glob(f"{hit[0]}/fold=*.json"))
    for path in infos:
        with open(path, encoding="utf-8") as f:
            info = json.load(f)
        with open(path[:-4] + "csv", "rb") as f:
            b = f.read()
        if hashlib.sha256(b).hexdigest() != info["csv_sha256"]:
            raise ValueError(f"{path}: csv khác SHA256 đã ghi")
        part = list(csv.DictReader(b.decode().splitlines()))
        if len(part) != info["n"]:
            raise ValueError(f"{path}: có {len(part)} dòng, json ghi {info['n']}")
        rows += part
        name = info["model"]
    if not infos or len(infos) != info["folds"] or len({r["image_id"] for r in rows}) != len(rows):
        raise ValueError(f"run {run}: thiếu phần hoặc có ảnh lặp")
    return name, sorted(rows, key=lambda r: r["image_id"])


def suspect(p1, y, fold):
    """Phiếu của một mô hình: (nghi với nhãn hiện tại, sẽ nghi nếu riêng nhãn của ảnh đó bị lật). `p1` là xác suất có ROP."""
    p1, y = np.asarray(p1, dtype=float), np.asarray(y)
    p = np.stack([1 - p1, p1])
    now, flipped = np.zeros(len(y), bool), np.zeros(len(y), bool)
    for f in np.unique(fold):
        for c in (0, 1):                                            # c: nhãn đang gán, o: lớp kia
            i, o = np.flatnonzero((fold == f) & (y == c)), 1 - c
            j = np.flatnonzero((fold == f) & (y == o))
            if len(i) < 2 or not len(j):
                raise ValueError(f"phần {f}: lớp {c} hoặc {o} quá ít ảnh")
            now[i] = (p[o, i] >= p[o, j].mean()) & (p[o, i] > p[c, i])
            own = (p[c, i].sum() - p[c, i]) / (len(i) - 1)          # lật nhãn thì ảnh này không còn góp vào ngưỡng lớp c
            flipped[i] = (p[c, i] >= own) & (p[c, i] > p[o, i])
    return now, flipped


def rule(votes, m, need=VOTES, max_rate=MAX_RATE):
    """Số phiếu cần để đánh cờ."""
    return need if (votes >= need).mean() <= max_rate else m


def by_exam(ids, flag, path):
    """Cờ theo lượt khám và theo chẩn đoán gốc, hoặc None khi chưa có tệp."""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8-sig") as f:
        ex = {r["image_id"]: r for r in csv.DictReader(f)}
    n, hit, diag = collections.Counter(), collections.Counter(), collections.Counter()
    for i, on in zip(ids, flag):
        r = ex[i]
        n[r["exam"]] += 1
        if on:
            hit[r["exam"]] += 1
            diag[r["diagnosis"]] += 1
    return {"diagnosis": dict(diag.most_common()), "exams": {e: {"n": n[e], "flagged": k} for e, k in hit.most_common()}}


def pick(rows, flagged, n=SHEET, per_group=PER_GROUP, seed=SEED):
    """Ảnh xem tay, thứ tự ngẫu nhiên: ảnh bị cờ (tối đa `per_group` mỗi nhóm bệnh nhân) và ảnh đối chứng không bị cờ, rải theo tỉ lệ
    nguồn × nhãn của phần bị cờ. Đối chứng cũng tối đa `per_group` mỗi nhóm, ưu tiên nhóm chưa lấy; được lấy từ nhóm có cờ, vì Ostrava
    chỉ có 5 nhóm dương."""
    rng = np.random.default_rng(seed)
    rows = [rows[i] for i in rng.permutation(len(rows))]
    seen, used, a, b = collections.Counter(), collections.Counter(), [], []
    for r in rows:
        if r["image_id"] in flagged and seen[r["split_group"]] < per_group:
            seen[r["split_group"]] += 1
            a.append(r)
    a = a[:n]
    rest = [r for r in rows if r["image_id"] not in flagged]
    for want in itertools.islice(itertools.cycle(a), n - len(a)):
        same = [r for r in rest if (r["source"], r["rop_binary"]) == (want["source"], want["rop_binary"]) and used[r["split_group"]] < per_group]
        if same:
            r = min(same, key=lambda r: used[r["split_group"]])
            used[r["split_group"]] += 1
            b.append(r)
            rest.remove(r)
    out = a + b
    return [out[i] for i in rng.permutation(len(out))]


PAGE = """<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>Xem tay ảnh nghi sai nhãn</title>
<style>body{font:15px system-ui,sans-serif;margin:24px;max-width:900px}.p{border-top:1px solid #ccc;padding:12px 0}.p img{width:512px;background:#000;display:block}
label{margin-right:16px}#bar{position:sticky;top:0;background:#fff;padding:8px 0;border-bottom:1px solid #999}</style></head><body>
<div id="bar"><b>Trong ảnh này có thấy dấu hiệu ROP không?</b> Chỉ xét ảnh đang hiện. Nên do bác sĩ nhãn khoa trả lời.
Đã trả lời: <span id="done">0</span>/@N@. <button onclick="dl()">Tải CSV</button></div>
@ROWS@
<script>
document.addEventListener('change',()=>{document.getElementById('done').textContent=document.querySelectorAll('input:checked').length});
function dl(){let s='image_id,answer\\n';document.querySelectorAll('.p').forEach(d=>{const c=d.querySelector('input:checked');
s+=d.dataset.id+','+(c?c.value:'')+'\\n'});const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([s],{type:'text/csv'}));
a.download='label_review.csv';a.click()}
</script></body></html>"""


def sheet(lake, seed=SEED):
    import cv2
    with open(f"{OUT}/label_issues.json", encoding="utf-8") as f:
        run = next(iter(json.load(f)["runs"].values()))
    with open(f"{OUT}/flags.csv", encoding="utf-8") as f:
        flagged = {r["image_id"] for r in csv.DictReader(f)}
    path = {os.path.basename(p)[:-4]: p for p in glob.glob(f"{lake}/objects/silver/**/*.png", recursive=True)}
    out = []
    for k, r in enumerate(pick(read(lake, run)[1], flagged, seed=seed), 1):
        b = cv2.imencode(".jpg", cv2.imread(path[r["image_id"]]), [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
        out.append(f'<div class="p" data-id="{r["image_id"]}"><b>{k}</b><img src="data:image/jpeg;base64,{base64.b64encode(b).decode()}">' + "".join(
            f'<label><input type="radio" name="q{k}" value="{v}"> {t}</label>' for v, t in (("rop", "có"), ("no", "không"), ("unsure", "không chắc"))) + "</div>")
    with open(f"{OUT}/sheet.html", "w", encoding="utf-8") as f:
        f.write(PAGE.replace("@N@", str(len(out))).replace("@ROWS@", "\n".join(out)))
    print(f"{len(out)} ảnh -> {OUT}/sheet.html")


def main(lake, *runs):
    got = [read(lake, r) for r in runs]
    names = [n for n, _ in got]
    if len(names) < VOTES or len(set(names)) != len(names):
        raise ValueError(f"cần ít nhất {VOTES} mô hình khác nhau, có {names}")
    first = got[0][1]
    for n, rows in got:
        if [[r[k] for k in KEYS] for r in rows] != [[r[k] for k in KEYS] for r in first]:
            raise ValueError(f"{n}: danh sách ảnh, nhãn hoặc cách chia khác {names[0]}")
    y = np.array([int(r["rop_binary"]) for r in first])
    fold = np.array([int(r["fold"]) for r in first])
    p = np.stack([sigmoid(np.array([float(r["logit"]) for r in rows])) for _, rows in got], 1)
    cast = [suspect(p[:, k], y, fold) for k in range(len(names))]
    now, flipped = (sum(c[i].astype(int) for c in cast) for i in (0, 1))
    need = rule(now, len(names))
    flag, caught = now >= need, flipped >= need

    group = np.array([r["split_group"] for r in first])
    size = collections.Counter(group[y == 1])
    big = max(size, key=size.get)                                   # nhóm dương lớn nhất: mô hình chấm nó học ít ảnh dương hơn hẳn
    cuts = {"tất cả": np.ones(len(y), bool), "nhóm dương lớn nhất": group == big, "trừ nhóm đó": group != big}
    cuts |= {f"phần {f}": fold == f for f in np.unique(fold)}
    cuts |= {f"{r[0]} {r[1]}".strip(): np.array([(x["source"], x["device"]) == r for x in first])
             for r in sorted({(x["source"], x["device"]) for x in first})}
    table = {}
    for name, k in cuts.items():
        g = collections.Counter(group[k & flag])
        table[name] = {"n": int(k.sum()), "flagged": int((k & flag).sum()), "flagged_pos": int((k & flag & (y == 1)).sum()),
                       "flagged_neg": int((k & flag & (y == 0)).sum()), "groups": len(g), "top_group": max(g.values(), default=0),
                       "flip_recall_pos": float(caught[k & (y == 1)].mean()) if (k & (y == 1)).any() else None,
                       "flip_recall_neg": float(caught[k & (y == 0)].mean()) if (k & (y == 0)).any() else None}
    out = {"data_version": DV, "runs": dict(zip(names, runs)), "votes_needed": need,
           "auc": {n: float(auc(y, p[:, i])) for i, n in enumerate(names)},
           "by_votes": {str(v): {"flagged": int((now >= v).sum()), "flip_recall": float((flipped >= v).mean())} for v in range(1, len(names) + 1)},
           "flip_recall": float(caught.mean()), "cuts": table,
           "by_exam": by_exam([r["image_id"] for r in first], flag, f"{OUT}/exams.csv")}
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/label_issues.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    given = np.where(y[:, None] == 1, p, 1 - p).mean(1)
    with open(f"{OUT}/flags.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([*KEYS, "votes", "p_given", "largest_group"])
        for i in sorted(np.flatnonzero(flag), key=lambda i: (-now[i], given[i], first[i]["image_id"])):
            w.writerow([*(first[i][k] for k in KEYS), now[i], f"{given[i]:.6f}", int(group[i] == big)])
    print(f"cần {need}/{len(names)} phiếu; cờ {flag.sum()}/{len(y)} ({flag.mean():.1%}); recall khi lật nhãn {caught.mean():.3f}", out["by_votes"])
    for name, t in table.items():
        print(name, t)
    return out


if __name__ == "__main__":
    sheet(*sys.argv[2:]) if sys.argv[1:2] == ["sheet"] else main(*sys.argv[1:])
