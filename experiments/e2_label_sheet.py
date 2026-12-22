"""E2: trang gán tay 200 cặp ứng viên của J4 (đề tài §7.1, "mẫu gán tay 200 cặp").

Lấy mẫu phân tầng từ `local.silver.dup_pairs` theo tương quan mạch máu, mỗi tầng một cỡ cố định (seed cố định):
  ≥ 0,8 (J4 coi là trùng) 60 · 0,5–0,8 60 · 0,3–0,5 40 · < 0,3 và pHash ≤ 4 (ứng viên khó) 40.
Trang HTML hiển thị hai ảnh cạnh nhau, giấu điểm số để người gán không bị ảnh hưởng. Người gán chọn
"trùng" (cùng một lần chụp, có thể đã crop, resize hoặc nén lại), "không trùng" hoặc "không chắc", rồi tải CSV về
và lưu vào `ref/e2_labels.csv`. Trang chứa ảnh bệnh nhân nên chỉ để ở `work/` (không commit).
Trên AWS, mẫu này dùng lại được: khóa là cặp `_id` (sha256). Thứ tự chọn và thứ tự hiển thị theo băm cố định của cặp
(xxhash64(a, b, SEED)), không phụ thuộc cách chia partition. Đã có `label_sample.csv` thì không ghi đè (đặt
E2_OVERWRITE=1 để tạo lại), vì nhãn đã gán gắn với mẫu đó.
Mẫu chỉ lấy từ ứng viên của J4 (LSH ∧ pHash ≤ 10), nên recall tính trên mẫu không gồm phần bị mất ở tầng lọc ứng viên.

    python3 -m experiments.e2_label_sheet           -> work/e2/label_sheet.html, work/e2/label_sample.csv
    python3 -m experiments.e2_label_sheet score     -> precision/recall của J4 trên nhãn ở ref/e2_labels.csv
"""
import base64
import html
import os
import sys

import cv2
from pyspark.sql import SparkSession, functions as F

from spark.qc.paths import local_path

RAW = os.environ.get("RAW_DIR", "data/raw")
OUT = "work/e2"
SEED = 20261222
STRATA = [("trung_j4", "vessel_corr >= 0.8", 60), ("cao", "vessel_corr >= 0.5 AND vessel_corr < 0.8", 60),
          ("vua", "vessel_corr >= 0.3 AND vessel_corr < 0.5", 40), ("kho", "vessel_corr < 0.3 AND hamming <= 4", 40)]


def thumb(path, side=320):
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    s = side / max(h, w)
    ok, b = cv2.imencode(".jpg", cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA),
                         [cv2.IMWRITE_JPEG_QUALITY, 85])
    return "data:image/jpeg;base64," + base64.b64encode(b.tobytes()).decode()


PAGE = """<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>E2 — gán tay cặp ảnh trùng</title>
<style>body{{font:15px system-ui,sans-serif;margin:24px;max-width:900px}}.p{{border-top:1px solid #ccc;padding:12px 0}}
.p img{{width:400px;height:auto;margin-right:8px;background:#000}}label{{margin-right:16px}}
#bar{{position:sticky;top:0;background:#fff;padding:8px 0;border-bottom:1px solid #999}}</style></head><body>
<div id="bar"><b>E2 — {n} cặp.</b> Trùng = cùng một lần chụp (có thể đã crop, đổi cỡ, nén lại). Hai lần chụp khác nhau
của cùng một mắt là <i>không trùng</i>. Đã gán: <span id="done">0</span>/{n}.
<button onclick="dl()">Tải CSV</button></div>
{rows}
<script>
const n={n};
function upd(){{document.getElementById('done').textContent=document.querySelectorAll('input:checked').length;}}
document.addEventListener('change',upd);
function dl(){{let s='pair_id,a,b,label\\n';document.querySelectorAll('.p').forEach(d=>{{const c=d.querySelector('input:checked');
s+=[d.dataset.id,d.dataset.a,d.dataset.b,c?c.value:''].join(',')+'\\n';}});
const u=URL.createObjectURL(new Blob([s],{{type:'text/csv'}}));const a=document.createElement('a');a.href=u;a.download='e2_labels.csv';a.click();}}
</script></body></html>"""


def main():
    spark = SparkSession.builder.appName("e2-label-sheet").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    p = spark.table("local.silver.dup_pairs")
    if os.path.exists(f"{OUT}/label_sample.csv") and os.environ.get("E2_OVERWRITE") != "1":
        raise SystemExit(f"{OUT}/label_sample.csv đã có (nhãn gán tay dựa trên mẫu này); đặt E2_OVERWRITE=1 để tạo lại")
    key = F.xxhash64("a", "b", F.lit(SEED))
    parts = [p.where(cond).orderBy(key, "a", "b").limit(k).withColumn("stratum", F.lit(name)) for name, cond, k in STRATA]
    s = parts[0]
    for x in parts[1:]:
        s = s.unionByName(x)
    img = spark.table("local.bronze.images").select("_id", "source", "source_path")
    s = (s.join(img.toDF("a", "src_a", "path_a"), "a").join(img.toDF("b", "src_b", "path_b"), "b")
          .orderBy(F.xxhash64("b", "a", F.lit(SEED + 1)), "a", "b").toPandas())
    s.insert(0, "pair_id", [f"p{i:03d}" for i in range(len(s))])
    os.makedirs(OUT, exist_ok=True)
    s[["pair_id", "a", "b", "src_a", "src_b", "path_a", "path_b", "hamming", "vessel_corr", "stratum"]].to_csv(
        f"{OUT}/label_sample.csv", index=False)
    rows = []
    for r in s.itertuples():
        rows.append(f'<div class="p" data-id="{r.pair_id}" data-a="{r.a}" data-b="{r.b}"><div><b>{r.pair_id}</b> · '
                    f'{html.escape(r.src_a)} ↔ {html.escape(r.src_b)}</div>'
                    f'<img src="{thumb(local_path(RAW, r.src_a, r.path_a))}"><img src="{thumb(local_path(RAW, r.src_b, r.path_b))}">'
                    f'<div>' + "".join(f'<label><input type="radio" name="{r.pair_id}" value="{v}"> {t}</label>'
                                       for v, t in (("dup", "trùng"), ("not_dup", "không trùng"), ("unsure", "không chắc")))
                    + "</div></div>")
    with open(f"{OUT}/label_sheet.html", "w", encoding="utf-8") as f:
        f.write(PAGE.format(n=len(s), rows="\n".join(rows)))
    print(f"{len(s)} cặp →", f"{OUT}/label_sheet.html;", dict(s.stratum.value_counts()))
    spark.stop()


def score(labels="ref/e2_labels.csv", sample=f"{OUT}/label_sample.csv", min_corr=0.8):
    """J4 coi là trùng khi vessel_corr ≥ min_corr; bỏ cặp 'không chắc' và cặp chưa gán. Mẫu phân tầng nên
    precision/recall ở đây là trên mẫu, chưa quy về tổng thể."""
    import pandas as pd
    lab = pd.read_csv(labels).merge(pd.read_csv(sample), on=["a", "b"], how="left", indicator=True,
                                    validate="one_to_one", suffixes=("", "_sample"))
    bad = lab[lab._merge != "both"]
    if len(bad):
        raise SystemExit(f"{len(bad)} nhãn không khớp cặp nào trong {sample}: mẫu đã bị tạo lại sau khi gán?")
    lab = lab[lab.label.isin(["dup", "not_dup"])]
    y, pred = lab.label == "dup", lab.vessel_corr >= min_corr
    tp, fp, fn = int((y & pred).sum()), int((~y & pred).sum()), int((y & ~pred).sum())
    print(f"{len(lab)} cặp đã gán (trùng {int(y.sum())}); J4: TP {tp} FP {fp} FN {fn}; "
          f"precision {tp / (tp + fp) if tp + fp else float('nan'):.3f}; recall {tp / (tp + fn) if tp + fn else float('nan'):.3f}")
    print(lab.groupby("stratum").label.value_counts().unstack(fill_value=0))


if __name__ == "__main__":
    score() if sys.argv[1:] == ["score"] else main()
