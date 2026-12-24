"""E17: thống kê chung có nhiễu mất bao nhiêu độ chính xác, và các phép tấn công lấy lại được gì. Chỉ đọc MongoDB, không in số đếm thật
của từng ô. Nhiễu lấy bằng numpy từ đúng phân bố của cơ chế OpenDP trong API (test_shared_stats so hai bên) để chạy đủ nhiều lần.

    python -m experiments.e17_private_stats work/e17
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from pymongo import MongoClient

from services.api.app import shared_stats as ss

EPS, KS, RUNS, YEAR = (0.1, 0.2, 0.3, 0.5, 1.0), (5, 10, 20), 4000, 2022
RNG = np.random.default_rng(20261224)


def noise(eps, shape):
    p = 1 - math.exp(-eps)
    return RNG.geometric(p, shape) - RNG.geometric(p, shape)


def accuracy(template, true, eps, k):
    parts = len(ss.TEMPLATES[template]["parts"])
    t = np.array(true).reshape(-1, parts)
    x = t + noise(eps, (RUNS, *t.shape))
    total, shown = t.sum(1), x.sum(2) >= ss.threshold(1 / eps, parts, k)
    pub = np.maximum(x, 0)
    big, small = total >= k, (total > 0) & (total < k)
    err = np.abs(pub.sum(2) - total) / np.maximum(total, 1)
    out = {"template": template, "epsilon": eps, "k": k, "shown_from": ss.threshold(1 / eps, parts, k), "cells_ge_k": int(big.sum()),
           "hidden_of_ge_k": float(1 - shown[:, big].mean()), "patients_in_shown": float((shown * total).sum(1).mean() / total.sum()),
           "small_cells": int(small.sum()), "small_shown": float(shown[:, small].mean()) if small.any() else None,
           "rel_err_median": float(np.median(err[shown])) if shown.any() else None, "rel_err_p90": float(np.quantile(err[shown], .9)) if shown.any() else None}
    if template == "rop_rate_by_ga_bw":
        rate = pub[..., 0] / np.maximum(pub.sum(2), 1)
        with np.errstate(invalid="ignore"):
            d = np.abs(rate - t[:, 0] / np.maximum(total, 1))
        out["rate_err_median"], out["rate_err_p90"] = (float(np.quantile(d[shown], q)) for q in (.5, .9))
        ga = np.array([c[0] for c in ss.domain(template)])
        def by_ga(counts, seen):
            c = [np.where((seen & (ga == g))[..., None], counts, 0).sum(-2) for g in ("<28", "28–31", "32–36")]
            return [np.where(a.sum(-1) > 0, a[..., 0] / np.maximum(a.sum(-1), 1), np.nan) for a in c]
        a, b, c = by_ga(pub, shown)
        out["trend_kept"] = float(((a > b) & (b > c)).mean())
        out["trend_true"] = [round(float(v), 3) for v in by_ga(t, np.ones(len(ga), bool))]
    return out


def guess(x, n):
    """Phép đoán tốt nhất (tỉ số hợp lý) khi có nhiều câu trả lời độc lập: đúng nếu dữ liệu giống n + 1 hơn n; hòa thì đoán bừa."""
    llr = (np.abs(x - n) - np.abs(x - n - 1)).sum(1)
    return np.where(llr == 0, RNG.integers(0, 2, len(x)), llr > 0)


def attacks():
    """Kẻ tấn công biết mọi người khác trong ô, chỉ không biết một người (ô thật 20 hoặc 21 người)."""
    out, n, runs = [], 20, 200000
    for eps in EPS:
        here = RNG.integers(0, 2, runs)
        one = n + here + noise(eps, runs)
        row = {"epsilon": eps, "bound": math.exp(eps) / (1 + math.exp(eps)), "one_answer": float(((one > n) == here).mean())}
        for m in (10, 100):                 # hỏi m lần: nhiễu mới mỗi lần (thiết kế ngây thơ) so với một bản công bố dùng chung
            h = RNG.integers(0, 2, 5000)
            row[f"fresh_noise_{m}"] = float((guess(n + h[:, None] + noise(eps, (5000, m)), n) == h).mean())
        h = RNG.integers(0, 2, 20000)       # 12 tháng, mỗi tháng một bản mới của cùng dữ liệu
        row["twelve_months"] = float((guess(n + h[:, None] + noise(eps, (20000, 12)), n) == h).mean())
        row["org_count_rmse"] = float(np.sqrt(((noise(eps, runs) - noise(eps, runs)) ** 2).mean()))     # hiệu hai bản trước và sau khi một đơn vị rút
        out.append(row)
    return out


def main(out):
    db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))[os.environ.get("MONGO_DB", "rop_ops")]
    orgs = sorted(o["_id"] for o in db.organizations.find({"share_aggregate": True, "status": "active"}))
    rows = ss.patients(db, orgs)
    years = [len({d.year for d in r["exams"]}) for r in rows]
    fixed = sum(t["epsilon"] for t in ss.TEMPLATES.values() if not t["year"])
    yearly = sum(t["epsilon"] for t in ss.TEMPLATES.values() if t["year"])
    res = {"orgs": orgs, "patients": len(rows), "with_rop_label": sum(r["rop"] is not None for r in rows), "year": YEAR, "runs": RUNS,
           "epsilon_per_patient_per_month": {"median": fixed + yearly * float(np.median(years)), "max": fixed + yearly * max(years)},
           "accuracy": [accuracy(t, ss.count(t, rows, YEAR if v["year"] else None), e, k) for t, v in ss.TEMPLATES.items() for e in EPS for k in KS],
           "attacks": attacks()}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "e17.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in res.items() if k not in ("accuracy", "attacks")})
    for r in res["accuracy"] + res["attacks"]:
        print({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()})


if __name__ == "__main__":
    main(sys.argv[1])
