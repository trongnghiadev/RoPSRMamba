"""E1: thông lượng và độ trễ nạp ảnh trên AWS (S3 → SQS → Lambda → MongoDB). Chỉ đọc: nhật ký của hàm, danh sách object và `images`.

    python -m experiments.e1_ingest --bucket <bucket> --mongo-host <cụm Atlas> --since 2026-12-26T01:44:00Z

Mỗi quãng hàm chạy liên tục (nghỉ dưới GAP giây) là một đợt. Độ trễ = `updated_at` trong MongoDB trừ giờ S3 ghi object, tính cho
ảnh được xử lý trong đợt và có object ghi từ `--since` trở đi; ảnh nạp bằng tin gửi thẳng vào hàng đợi không có số này.
Hàm lấy `updated_at` ngay trước khi ghi bronze, ảnh nhỏ và MongoDB, nên độ trễ chưa gồm các bước ghi đó.
Kết quả ghi vào `work/e1/<giờ bắt đầu>.json`.
"""
import argparse
import json
import re
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

LOG_GROUP, REGION, GAP = "/aws/lambda/rop-ingest", "ap-south-1", 8.0
REPORT = re.compile(r"REPORT RequestId: (\S+)\s+Duration: ([\d.]+) ms")
INIT = re.compile(r"Init Duration: ([\d.]+) ms")
COUNTS = re.compile(r"\t(\S+)\t(\{\"counts\".*\})")


def invocations(events):
    """Gộp nhật ký thành từng lần gọi: giờ bắt đầu/kết thúc (giây), số ảnh theo kết quả, số tin lỗi."""
    counts, out = {}, []
    for e in events:
        m = COUNTS.search(e["message"])
        if m:
            counts[m[1]] = json.loads(m[2])
    for e in events:
        m = REPORT.search(e["message"])
        if not m:
            continue
        init, c, end = INIT.search(e["message"]), counts.get(m[1]), e["timestamp"] / 1000
        out.append({"start": end - float(m[2]) / 1000, "end": end, "ms": float(m[2]), "init_ms": float(init[1]) if init else None,
                    "counts": c["counts"] if c else {}, "failed": c["failed_messages"] if c else 0, "crashed": c is None})
    return sorted(out, key=lambda x: x["start"])


def runs(inv, gap=GAP):
    """Tách thành các đợt: đợt mới bắt đầu khi mọi lần gọi trước đã xong ít nhất `gap` giây."""
    out, end = [], None
    for x in inv:
        if end is None or x["start"] - end >= gap:
            out.append([])
            end = x["end"]
        out[-1].append(x)
        end = max(end, x["end"])
    return out


def peak(inv):
    """Số lần gọi chạy song song nhiều nhất."""
    n = top = 0
    for _, d in sorted([(x["start"], 1) for x in inv] + [(x["end"], -1) for x in inv]):
        n += d
        top = max(top, n)
    return top


def finish(inv, q):
    """Số giây từ đầu đợt đến khi xong phần q của số ảnh (tính theo lúc từng lần gọi kết thúc)."""
    total, n = sum(sum(x["counts"].values()) for x in inv), 0
    for x in sorted(inv, key=lambda x: x["end"]):
        n += sum(x["counts"].values())
        if n >= q * total:
            return x["end"] - inv[0]["start"]


def latencies(docs, wrote, lo, hi):
    """(độ trễ từng ảnh cập nhật trong [lo, hi], số ảnh bị loại vì giờ S3 muộn hơn giờ cập nhật)."""
    v = [u - wrote[k] for k, u in docs if k in wrote and lo <= u <= hi]
    return [x for x in v if x >= 0], sum(x < 0 for x in v)


def quantile(v, q):
    v = sorted(v)
    i = q * (len(v) - 1)
    lo = int(i)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (i - lo)


def summary(run, latency=()):
    by = defaultdict(int)
    for x in run:
        for k, n in x["counts"].items():
            by[k] += n
    images, sec = sum(by.values()), max(x["end"] for x in run) - run[0]["start"]
    per = [x["ms"] / sum(x["counts"].values()) for x in run if x["counts"]]
    return {"images": images, "seconds": round(sec, 1), "images_per_min": round(60 * images / sec) if sec else None, "results": dict(by),
            "invocations": len(run), "peak_concurrency": peak(run),
            "mean_concurrency": round(sum(x["ms"] for x in run) / 1000 / sec, 1) if sec else None,
            "done_50_s": round(finish(run, .5), 1), "done_95_s": round(finish(run, .95), 1), "cold_starts": sum(x["init_ms"] is not None for x in run),
            "failed_messages": sum(x["failed"] for x in run), "crashed": sum(x["crashed"] for x in run),
            "ms_per_image_median": round(statistics.median(per), 1) if per else None,
            "latency_s": {"n": len(latency), "p50": round(quantile(latency, .5), 1), "p95": round(quantile(latency, .95), 1), "max": round(max(latency), 1)} if latency else None}


def overall(rows):
    """Trung vị và IQR của thông lượng qua các đợt."""
    v = [r["images_per_min"] for r in rows if r["images_per_min"]]
    return {"runs": len(v), "median": quantile(v, .5), "q1": quantile(v, .25), "q3": quantile(v, .75)} if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--mongo-host", required=True)
    ap.add_argument("--since", required=True, help="giờ UTC, dạng 2026-12-26T01:44:00Z")
    ap.add_argument("--min-images", type=int, default=1000, help="chỉ lấy trung vị trên các đợt có ít nhất chừng này ảnh")
    a = ap.parse_args()
    import boto3
    from pymongo import MongoClient
    since = datetime.fromisoformat(a.since.replace("Z", "+00:00"))
    pages = boto3.client("logs", region_name=REGION).get_paginator("filter_log_events").paginate(
        logGroupName=LOG_GROUP, startTime=int(since.timestamp() * 1000), filterPattern="?REPORT ?counts")
    inv = invocations([e for p in pages for e in p["events"]])
    wrote = {}
    for p in boto3.client("s3", region_name=REGION).get_paginator("list_objects_v2").paginate(Bucket=a.bucket, Prefix="landing/source="):
        wrote.update({o["Key"]: o["LastModified"].timestamp() for o in p.get("Contents", []) if o["LastModified"] >= since})
    images = MongoClient(f"mongodb+srv://{a.mongo_host}/?authMechanism=MONGODB-AWS&authSource=%24external", tz_aware=True)["rop_ops"].images
    docs = [(f"landing/source={d['source']}/{d['source_path']}", d["updated_at"].timestamp())
            for d in images.find({"updated_at": {"$gte": since}}, {"source": 1, "source_path": 1, "updated_at": 1})]
    rows = []
    for r in runs(inv):
        lo, hi = r[0]["start"], max(x["end"] for x in r)
        lat, dropped = latencies(docs, wrote, lo, hi)
        rows.append({"start": datetime.fromtimestamp(lo, timezone.utc).isoformat(timespec="seconds"), **summary(r, lat), "latency_dropped": dropped})
        print(json.dumps(rows[-1], ensure_ascii=False))
    res = {"since": a.since, "min_images": a.min_images, "images_per_min": overall([r for r in rows if r["images"] >= a.min_images]), "runs": rows}
    print("thông lượng (ảnh/phút):", res["images_per_min"])
    out = Path("work/e1") / f"{since:%Y%m%dT%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf8")
    print(out)


if __name__ == "__main__":
    main()
