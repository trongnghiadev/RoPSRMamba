"""E2 (phần khử trùng giữa nguồn, đề tài §7.1): precision/recall từng phương pháp trên khối Shenzhen × ROP-VL.

Khối này được so vét cạn: mọi cặp (tệp ROP-VL, tệp Shenzhen), 2.020 × 1.099 = 2.219.980 cặp. Không thành viên nào
của 22 cặp có tệp trùng SHA256, và hai nguồn không chung SHA256 nào, nên so theo tệp không làm lệch kết quả. Đáp án là 22 cặp
trùng của khảo sát (`data/raw/rop_vl/_inspect/overlap_shenzhen.csv`), tìm bằng cách so mỗi ảnh ROP-VL với mọi ảnh
Shenzhen bằng tương quan mạch máu (trùng ≥ 0,82, cặp tốt nhất còn lại ≤ 0,3).
Lưu ý: đáp án đến từ chính một phép đo mạch máu, nên recall/precision của các phương pháp dùng mạch máu ở đây là
sự nhất quán với khảo sát, không phải kiểm chứng độc lập; mẫu gán tay (experiments/e2_label_sheet.py) bổ sung phần đó.

Phương pháp:
  sha256         trùng tuyệt đối
  dhash≤10       dHash 256 bit (16×16), khác ≤ 10 bit: cách phổ biến, cũng là cách khảo sát dùng trong một bộ
  phash≤10       pHash 64 bit của J4, khác ≤ 10 bit, không xác nhận
  vessel≥0.8     tương quan mạch máu của J4 trên mọi cặp (không lọc ứng viên): cận trên của tầng xác nhận
  j4             LSH 8 băng × 8 bit ∧ pHash ≤ 10 ∧ mạch máu ≥ 0,8 (đúng logic spark/jobs/j4_dedup.py)

    python3 -m experiments.e2_dedup        -> work/stats/e2/e2_cross_source.csv
"""
import csv
import hashlib
import os
import time

import cv2
import numpy as np
import pandas as pd

from spark.dedup.features import DESC_LEN, phash64, vessel_desc
from spark.jobs.j4_dedup import BAND_BITS, BANDS, MAX_HAMMING, MIN_CORR

RAW = "data/raw"
OUT = "work/stats/e2"
DHASH_MAX = 10


def dhash256(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    s = cv2.resize(g, (17, 16), interpolation=cv2.INTER_AREA).astype(np.int16)
    return np.packbits((s[:, 1:] > s[:, :-1]).flatten())                      # 32 byte


def load(paths):
    sha, dh, ph, ds = [], [], [], []
    for p in paths:
        data = open(p, "rb").read()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        sha.append(hashlib.sha256(data).hexdigest())
        dh.append(dhash256(img))
        ph.append(phash64(img) & ((1 << 64) - 1))
        ds.append(np.frombuffer(vessel_desc(img), np.float16).astype(np.float32))
    return sha, np.stack(dh), np.array(ph, dtype=np.uint64), np.stack(ds)


def popcount_u8(x):
    return np.unpackbits(x, axis=-1).sum(-1)


def ham_u64(a, b):
    x = a[:, None] ^ b[None, :]
    return np.unpackbits(x.view(np.uint8).reshape(x.shape + (8,)), axis=-1).sum(-1)


def main():
    t0 = time.time()
    ov = pd.read_csv(f"{RAW}/rop_vl/_inspect/overlap_shenzhen.csv")
    rv = pd.read_csv(f"{RAW}/rop_vl/_inspect/manifest.csv")
    sz = pd.read_csv(f"{RAW}/shenzhen/_inspect/manifest.csv")
    rv_keys = sorted({f"{c}/{f}" for c, f in zip(rv.cls, rv.file)})
    sz_keys = sorted({f"{c}/{f}" for c, f in zip(sz.cls, sz.file)})
    A = load([f"{RAW}/rop_vl/extracted/Image/{k}" for k in rv_keys])
    B = load([f"{RAW}/shenzhen/extracted/ROP dataset/image/{k}" for k in sz_keys])
    t_feat = time.time() - t0
    ia, ib = {k: i for i, k in enumerate(rv_keys)}, {k: i for i, k in enumerate(sz_keys)}
    truth = np.zeros((len(rv_keys), len(sz_keys)), bool)
    for a, b in zip(ov.ropvl, ov.shz):
        truth[ia[a], ib[b]] = True
    assert truth.sum() == 22

    t1 = time.time()
    sha_eq = np.array(A[0])[:, None] == np.array(B[0])[None, :]
    dham = np.stack([popcount_u8(A[1][i][None, :] ^ B[1]) for i in range(len(rv_keys))])
    pham = ham_u64(A[2], B[2])
    corr = A[3] @ B[3].T
    mask = np.uint64((1 << BAND_BITS) - 1)
    band = np.zeros_like(truth)
    for k in range(BANDS):
        sh = np.uint64(k * BAND_BITS)
        band |= ((A[2] >> sh) & mask)[:, None] == ((B[2] >> sh) & mask)[None, :]
    t_pairs = time.time() - t1
    methods = {
        "sha256": sha_eq,
        f"dhash≤{DHASH_MAX}": dham <= DHASH_MAX,
        f"phash≤{MAX_HAMMING}": pham <= MAX_HAMMING,
        f"vessel≥{MIN_CORR}": corr >= MIN_CORR,
        "j4": band & (pham <= MAX_HAMMING) & (corr >= MIN_CORR),
    }
    vessel_scored = {"sha256": 0, f"dhash≤{DHASH_MAX}": 0, f"phash≤{MAX_HAMMING}": 0,
                     f"vessel≥{MIN_CORR}": truth.size, "j4": int((band & (pham <= MAX_HAMMING)).sum())}
    rows = []
    for name, pred in methods.items():
        tp, fp = int((pred & truth).sum()), int((pred & ~truth).sum())
        fn = int((~pred & truth).sum())
        p = tp / (tp + fp) if tp + fp else float("nan")
        r = tp / (tp + fn)
        rows.append({"method": name, "pairs_total": truth.size, "pairs_scored_by_vessel": vessel_scored[name],
                     "tp": tp, "fp": fp, "fn": fn,
                     "precision": round(p, 4), "recall": round(r, 4),
                     "f1": round(2 * p * r / (p + r), 4) if tp else 0.0})
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/e2_cross_source.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"ROP-VL {len(rv_keys)} ảnh × Shenzhen {len(sz_keys)} ảnh = {truth.size:,} cặp; đặc trưng {t_feat:.0f} s, so cặp {t_pairs:.1f} s")
    print(f"{'phương pháp':<12} {'TP':>4} {'FP':>8} {'FN':>4} {'precision':>10} {'recall':>7} {'F1':>6}")
    for r in rows:
        print(f"{r['method']:<12} {r['tp']:>4} {r['fp']:>8} {r['fn']:>4} {r['precision']:>10} {r['recall']:>7} {r['f1']:>6}")
    t = corr[truth]
    nt = corr[~truth]
    print(f"mạch máu: cặp trùng thấp nhất {t.min():.3f}; cặp không trùng cao nhất {nt.max():.3f}; "
          f"pHash cặp trùng lệch tối đa {int(pham[truth].max())} bit; dHash cặp trùng lệch tối đa {int(dham[truth].max())} bit")
    print(f"J4 chấm mạch máu {vessel_scored['j4']:,} cặp ứng viên ({vessel_scored['j4'] / truth.size:.2%} số cặp); DESC_LEN {DESC_LEN}")


if __name__ == "__main__":
    main()
