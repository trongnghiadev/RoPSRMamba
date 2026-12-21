"""Bộ đo hiệu năng dùng chung cho thí nghiệm (đề tài §7): đo thời gian và bộ nhớ đỉnh của cả cây tiến trình
(gồm JVM của Spark), lặp nhiều lần, bỏ lần khởi động, ghi từng lần chạy vào MongoDB `pipeline_runs`
và CSV trong work/stats/bench/.

    from experiments.bench import Bench
    b = Bench("E3", scale="10x")
    b.measure("duckdb", fn, repeats=5)
    b.summary()        # trung vị, IQR theo cấu hình
"""
import csv
import os
import platform
import statistics
import threading
import time
import uuid
from datetime import datetime, timezone

import psutil
from pymongo import MongoClient

OUT = "work/stats/bench"


class PeakRSS:
    """Lấy mẫu RSS của tiến trình hiện tại và mọi tiến trình con mỗi 20 ms."""

    def __init__(self, every=0.02):
        self.every, self.peak, self._stop = every, 0, threading.Event()

    def _rss(self):
        p = psutil.Process()
        total = p.memory_info().rss
        for c in p.children(recursive=True):
            try:
                total += c.memory_info().rss
            except psutil.Error:
                pass
        return total

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self._rss())
            time.sleep(self.every)

    def __enter__(self):
        self.peak = self._rss()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join()
        self.peak = max(self.peak, self._rss())


def quartiles(xs):
    xs = sorted(xs)
    if len(xs) < 2:
        return xs[0], xs[0], xs[0]
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return q[0], statistics.median(xs), q[2]


class Bench:
    def __init__(self, experiment, scale, mongo_uri=None, note=None):
        self.experiment, self.scale, self.note = experiment, scale, note
        self.batch = f"{experiment}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
        uri = mongo_uri or os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
        self.coll = MongoClient(uri, serverSelectionTimeoutMS=3000).rop_ops.pipeline_runs
        self.rows = []
        self.host = {"cpus": psutil.cpu_count(), "mem_gb": round(psutil.virtual_memory().total / 2**30, 1),
                     "python": platform.python_version(), "machine": platform.machine()}

    # peak_rss_mb tính cả JVM của Spark. JVM không trả bộ nhớ về hệ điều hành nên trong một tiến trình đo,
    # con số này chỉ tăng: dùng làm mức trần, không dùng để so bộ nhớ giữa các cấu hình Spark.
    def measure(self, config, fn, repeats=5, warmup=1, **extra):
        """fn() trả về dict tùy ý (vd. {"rows_out": n, "mongo_docs": m}); lưu kèm mỗi lần chạy."""
        for i in range(warmup + repeats):
            with PeakRSS() as mem:
                t = time.perf_counter()
                info = fn() or {}
                secs = time.perf_counter() - t
            if i < warmup:
                continue
            r = {"batch": self.batch, "experiment": self.experiment, "scale": self.scale, "config": config,
                 "run": i - warmup + 1, "seconds": round(secs, 4), "peak_rss_mb": round(mem.peak / 2**20, 1), **extra, **info}
            self.rows.append(r)
            self.coll.insert_one(dict(r, _id=f"{self.batch}-{config}-{r['run']}", kind="bench", host=self.host,
                                      note=self.note, at=datetime.now(timezone.utc)))
        return [r for r in self.rows if r["config"] == config]

    def tag(self, config, **fields):
        """Gắn thêm trường (vd. check) cho mọi lần chạy của một cấu hình, cả trong CSV lẫn pipeline_runs."""
        for r in self.rows:
            if r["config"] == config:
                r.update(fields)
        self.coll.update_many({"batch": self.batch, "config": config}, {"$set": fields})

    def summary(self, path=None):
        os.makedirs(OUT, exist_ok=True)
        path = path or f"{OUT}/{self.experiment}_{self.scale}.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in self.rows for k in r}))
            w.writeheader()
            w.writerows(self.rows)
        out = []
        for cfg in dict.fromkeys(r["config"] for r in self.rows):
            rs = [r for r in self.rows if r["config"] == cfg]
            q1, med, q3 = quartiles([r["seconds"] for r in rs])
            out.append({"config": cfg, "n": len(rs), "median_s": round(med, 3), "iqr_s": round(q3 - q1, 3),
                        "peak_rss_mb": max(r["peak_rss_mb"] for r in rs),
                        **{k: rs[0][k] for k in rs[0] if k in ("rows_out", "mongo_docs", "check")}})
        return out


def print_table(rows):
    if not rows:
        return
    keys = list(rows[0])
    w = {k: max(len(k), *(len(str(r.get(k, ""))) for r in rows)) for k in keys}
    print("  ".join(k.ljust(w[k]) for k in keys))
    for r in rows:
        print("  ".join(str(r.get(k, "")).ljust(w[k]) for k in keys))
