"""E14 theo ngày khám: mốc drift của ROP-VL có dùng được cho luồng đến đúng thứ tự thời gian không (đề tài §6.15.1). Mô phỏng trên số đo QC.

`e14_online_drift.py` xáo lượt khám nên không thấy ảnh ROP-VL đổi theo năm. Ở đây, với mỗi thời điểm T: mốc và ngưỡng chỉ dùng ảnh train trước T;
luồng là mọi ảnh từ T trở đi theo thứ tự ngày khám, trừ bệnh nhân có trong mốc. Ngày khám ROP-VL là ngày thật (Ostrava là giả lập nên không đo).

- Báo nhầm: tỉ lệ cửa sổ 100 ảnh bị báo, bỏ cửa sổ đầu vì nó không bao giờ báo được; trung bình của 10 cách đặt điểm đầu cửa sổ (lệch 0, 10, …, 90
  ảnh). Luồng dài 510–987 ảnh nên chỉ có 5–9 cửa sổ không chồng nhau, và luồng của các T chồng lên nhau.
- Mốc đem dùng lấy ảnh train tới hết dữ liệu nên không còn ảnh nào sau nó. Hàng "mốc đem dùng" đo trên ảnh ngoài train từ 2015, tức
  phần lớn là ảnh cũ hơn mốc.
- Sự cố: 200–299 ảnh bình thường rồi 1.000 ảnh từ máy khác hoặc ảnh làm hỏng, lượt khám lấy có hoàn lại từ luồng sau T.
    python3 -m experiments.e14_by_date prepare       (sau e14_online_drift prepare; cần MongoDB và data/raw)
    python3 -m experiments.e14_by_date run
"""
import argparse
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from experiments.e14_online_drift import (BY_DATE, FEATURES, NUMERIC, OUT, ROP_VL_LAST, ROP_VL_SINCE, alerts, binned, calibrate, damaged, group,
                                          load, pick, recent, replay, windows, with_dates)
from spark.drift.online import build_reference

CUTS = ("2020-07-01", "2021-01-01", "2021-07-01", "2022-01-01", "2022-07-01")
W = 100
ALL = 10 ** 6
BASES = {"mọi năm, ba đặc trưng (mốc cũ)": ("", ALL, FEATURES), "mọi năm, hai đặc trưng": ("", ALL, NUMERIC),
         "từ 2015, ba đặc trưng": (ROP_VL_SINCE, ALL, FEATURES), "từ 2015, hai đặc trưng": (ROP_VL_SINCE, ALL, NUMERIC),
         "300 ảnh cuối từ 2015, hai đặc trưng": (ROP_VL_SINCE, ROP_VL_LAST, NUMERIC)}
CHOSEN = "300 ảnh cuối từ 2015, hai đặc trưng"
EXPORTED = "mốc đem dùng"
CAMERAS = {"RetCam 3 (Ostrava)": ("ostrava", "Clarity RetCam 3"), "RetCam 3 (FARFUM)": ("farfum", "Clarity RetCam 3"), "Phoenix ICON": ("ostrava", "Phoenix ICON"),
           "RetCam Envision": ("ostrava", "Natus RetCam Envision"), "Forus Neo": ("hvdropdb", "Forus 3nethra Neo")}


def prepare():
    from pymongo import MongoClient
    db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))[os.environ.get("MONGO_DB", "rop_ops")]
    date = {c["_id"]: c["exam_date"].strftime("%Y-%m-%d") for c in db.cases.find({"org_id": "org_rop_vl"}, {"exam_date": 1})}
    rows = [(i["_id"], date[i["case_id"]], i["source_path"])
            for i in db.images.find({"org_id": "org_rop_vl", "status": "ingested"}, {"case_id": 1, "source_path": 1})]
    pd.DataFrame(rows, columns=["image_id", "exam_date", "source_path"]).to_parquet(f"{OUT}/rop_vl_dates.parquet", index=False)
    late = [(i, "rop_vl", p) for i, d, p in rows if d >= ROP_VL_SINCE]
    with ProcessPoolExecutor(6) as ex:
        bad = [r for rs in ex.map(damaged, late, chunksize=20) for r in rs]
    pd.DataFrame(bad).to_parquet(f"{OUT}/rop_vl_damaged.parquet", index=False)
    print(len(rows), "ảnh;", len(bad), "ảnh làm hỏng")


def before_after(d, cut, since, last=ALL):
    """→ (ảnh làm mốc: `last` ảnh train cuối trong [since, cut); luồng: từ cut trở đi, theo ngày khám, không trùng bệnh nhân với mốc).
    cut = EXPORTED: mốc lấy tới hết dữ liệu, luồng là ảnh ngoài train từ `since`."""
    whole = cut == EXPORTED
    ref = recent(d[(d.split == "train") & (whole | (d.exam_date < cut))], since, last)
    live = d[(d.exam_date >= (since if whole else cut)) & (d.split.ne("train") | (not whole)) & ~d.patient_key.isin(ref.patient_key)]
    return ref, live.sort_values(BY_DATE).reset_index(drop=True)


def cell(args):
    cut, name, reps = args
    since, last, features = BASES[name]
    every = load()[0]
    mine, live = before_after(with_dates(every), cut, since, last)
    ref, thr = build_reference(mine), calibrate(np.random.default_rng(0), mine, W, 1000, 1000, features=features)
    b = binned(ref, live)
    hit = np.mean([alerts(windows(ref, b, np.arange(k, len(live)), W), thr)[1:].mean() for k in range(0, W, 10)])
    row = {"T": cut, "mốc": name, "ảnh mốc": len(mine), "ảnh luồng": len(live), "cửa sổ bị báo": hit, **{f"ngưỡng {f}": thr[f] for f in features}}
    if name != CHOSEN:
        return row, []
    swap = {f"đổi sang {c}": group(pick(every, *x)) for c, x in CAMERAS.items()}
    bad = pd.read_parquet(f"{OUT}/rop_vl_damaged.parquet")
    for kind, label in (("dark50", "tối 50 %"), ("dark20", "tối 20 %"), ("blur2", "mờ sigma 2"), ("blur05", "mờ sigma 0,5")):
        x, y = bad[bad.kind == kind].set_index("image_id"), live.copy()
        for f in NUMERIC:
            y[f] = x[f].loc[y.image_id].values
        swap[label] = group(y)
    base, rng, out = group(live), np.random.default_rng(41), []
    for label, g in swap.items():
        b1, delay = binned(ref, g["df"]), []
        for _ in range(reps):
            at = 200 + int(rng.integers(W))
            i, j = replay(rng, base, at), replay(rng, g, 1000)
            seq = {f: np.concatenate([b[f][i], b1[f][j]]) for f in FEATURES}
            end = (np.flatnonzero(alerts(windows(ref, seq, np.arange(at + 1000), W), thr)) + 1) * W - at
            delay.append(end[end > 0][0] if (end > 0).any() else np.inf)
        delay = np.sort(delay)
        out.append({"T": cut, "sự cố": label, "phát hiện": np.isfinite(delay).mean(), "trung vị": np.median(delay), "p95": delay[int(0.95 * reps)]})
    return row, out


def run(reps=1000):
    with ProcessPoolExecutor(6) as ex:
        res = list(ex.map(cell, [(t, n, reps) for t in CUTS for n in BASES] + [(EXPORTED, n, reps) for n in ("từ 2015, hai đặc trưng", CHOSEN)]))
    quiet, late = pd.DataFrame([r for r, _ in res]), pd.DataFrame([x for _, xs in res for x in xs])
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("Tỉ lệ cửa sổ bị báo, luồng đúng thứ tự ngày khám\n", quiet.round(2).to_string(index=False))
    print(f"\nSố ảnh từ lúc sự cố đến lúc báo, mốc {CHOSEN}\n", late.round(3).to_string(index=False))
    quiet.to_csv(f"{OUT}/by_date_false_alarm.csv", index=False)
    late.to_csv(f"{OUT}/by_date_delay.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["prepare", "run"])
    {"prepare": prepare, "run": run}[p.parse_args().step]()
