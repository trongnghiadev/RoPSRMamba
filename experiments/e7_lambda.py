"""E7: tốc độ và chi phí suy luận trên Lambda (đề tài §7.1). Gọi thẳng hàm `rop-inference`, không qua hàng đợi, nên không ghi dự đoán hay job nào.

    python -m experiments.e7_lambda cold work/lake          # 5 lời gọi cùng lúc sau khi hàm nghỉ đủ lâu, chỉ giữ lần khởi động nguội
    python -m experiments.e7_lambda warm work/lake          # 100 ảnh, lần lượt từng ảnh, DenseNet-121 rồi cả bốn mô hình
    python -m experiments.e7_lambda load work/lake 1000     # 1.000 ảnh, 3 lời gọi cùng lúc, bằng giới hạn của hàng đợi
    python -m experiments.e7_lambda report                  # gộp các lần đo

Thời gian là `Duration` và `Init Duration` Lambda tự báo, không gồm mạng từ máy đo tới AWS. Mỗi lần đo so xác suất với `val_onnx.csv`; lệch quá
1e-4 thì dừng. Kết quả ghi vào `work/e7/<phần>-<thời điểm>.json`. Cần thông tin đăng nhập AWS và `AWS_REGION`.
"""
import base64
import glob
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

OUT, FUNCTION = "work/e7", "rop-inference"
MODEL = "densenet121.ra_in1k:d057bbc6ed34"
USD_GB_S, USD_REQUEST = 0.0000166667, 0.0000002      # ap-south-1, x86, bậc đầu, giá niêm yết 26/12/2026
USD_GPU_HOUR = 0.8106                                # endpoint SageMaker ml.g4dn.xlarge ở ap-south-1, cùng ngày; chỉ có giá, chưa đo tốc độ
MAX_PARALLEL = 5                                     # tài khoản chỉ chạy được 10 hàm cùng lúc, chừa phần cho API
FIELDS = {"ms": r"RequestId: \S+\s+Duration: ([\d.]+) ms", "billed_ms": r"Billed Duration: ([\d.]+) ms", "memory_mb": r"Memory Size: (\d+) MB",
          "peak_mb": r"Max Memory Used: (\d+) MB", "init_ms": r"Init Duration: ([\d.]+) ms"}


def parse_report(log):
    """Dòng REPORT của Lambda → số. `init_ms` chỉ có ở lần khởi động nguội."""
    line = next((x for x in log.splitlines() if x.startswith("REPORT ")), None)
    if line is None:
        raise ValueError("log không có dòng REPORT")
    out = {}
    for k, pattern in FIELDS.items():
        m = re.search(pattern, line)
        out[k] = float(m[1]) if m else None
    if None in (out["ms"], out["billed_ms"], out["memory_mb"]):
        raise ValueError(f"dòng REPORT thiếu số: {line}")
    return out


def percentile(xs, q):
    """Hạng gần nhất: giá trị đo thật, không nội suy."""
    xs = sorted(xs)
    return xs[max(0, -(-len(xs) * q // 100) - 1)]


def cost_per_1000(rows):
    """USD cho 1.000 ảnh theo giá niêm yết, chưa trừ hạn mức miễn phí."""
    gb_s = sum(r["billed_ms"] / 1000 * r["memory_mb"] / 1024 for r in rows) / len(rows)
    usd = gb_s * USD_GB_S + USD_REQUEST
    return {"gb_s_per_image": gb_s, "usd_per_1000": 1000 * usd, "images_per_hour_equal_gpu": USD_GPU_HOUR / usd}


def summary(rows):
    out = {"n": len(rows), "p50_ms": percentile([r["ms"] for r in rows], 50), "p95_ms": percentile([r["ms"] for r in rows], 95),
           "max_ms": max(r["ms"] for r in rows), "peak_mb": max(r["peak_mb"] for r in rows), **cost_per_1000(rows)}
    steps = rows[0]["steps"]
    return {**out, "steps_p50_ms": {k: percentile([r["steps"][k] for r in rows], 50) for k in steps}}


def invoke(client, event, want):
    from services.inference.try_container import TOL, prob
    r = client.invoke(FunctionName=FUNCTION, LogType="Tail", Payload=json.dumps(event).encode())
    body = json.load(r["Payload"])
    if r.get("FunctionError") or "models" not in body or not body["models"]:
        raise RuntimeError(f"{event['image_key']}: {body}")
    worst = max(abs(m["prob"] - prob(want[m["id"]])) for m in body["models"])
    if worst > TOL:
        raise RuntimeError(f"{event['image_key']}: xác suất lệch {worst:.1e}")
    return {**parse_report(base64.b64decode(r["LogResult"]).decode()), "cold": body["cold"], "steps": body["ms"], "prob_diff": worst}


def run(client, events, parallel):
    if parallel > MAX_PARALLEL:
        raise ValueError(f"tối đa {MAX_PARALLEL} lời gọi cùng lúc")
    t = time.perf_counter()
    with ThreadPoolExecutor(parallel) as pool:
        rows = list(pool.map(lambda e: invoke(client, *e), events))
    return rows, time.perf_counter() - t


def events(lake, n, models=None):
    """n ảnh val rải đều nguồn × nhãn, kèm logit đã đo trước."""
    from services.inference.try_container import load_real, sample
    all_models, want, images = load_real(lake)
    chosen = [m for m in all_models if models is None or m["id"] in models]
    ids = sample(images, set.intersection(*(set(v) for v in want.values())), n)
    return [({"image_key": images[i]["s3"]["bronze"].split("/", 3)[3], "models": chosen}, {m["id"]: want[m["id"]][i] for m in chosen}) for i in ids]


def save(part, data):
    os.makedirs(OUT, exist_ok=True)
    at = datetime.now(timezone.utc)
    path = f"{OUT}/{part}-{at:%Y%m%dT%H%M%S}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"part": part, "at": at.isoformat(), **data}, f, ensure_ascii=False, indent=1)
    print(path)


def report():
    parts = {}
    for p in sorted(glob.glob(f"{OUT}/*-*.json")):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        parts.setdefault(d["part"], []).append(d)
    cold = [r for d in parts.get("cold", []) for r in d["rows"]]
    if cold:
        total = [r["ms"] + (r["init_ms"] or 0) for r in cold]
        print(f"nguội: {len(cold)} lần, p50 {percentile(total, 50):.0f} ms, p95 {percentile(total, 95):.0f} ms (gồm khởi động)")
    for d in parts.get("warm", []) + parts.get("load", []):
        for name, s in d["summary"].items():
            rate = f", {s['images_per_min']:.0f} ảnh/phút" if "images_per_min" in s else ""
            rate += f", {s['cold']} lần nguội" if s.get("cold") else ""
            print(f"{d['part']} {name}: {s['n']} ảnh, p50 {s['p50_ms']:.0f} ms, p95 {s['p95_ms']:.0f} ms, {s['usd_per_1000']:.4f} USD/1.000 ảnh{rate}; "
                  f"bằng tiền một endpoint GPU ở {s['images_per_hour_equal_gpu']:,.0f} ảnh/giờ")


def main(argv):
    if argv == ["report"]:
        return report()
    if len(argv) < 2 or argv[0] not in ("cold", "warm", "load"):
        sys.exit(__doc__)
    import boto3
    from botocore.config import Config
    client = boto3.client("lambda", config=Config(read_timeout=130, max_pool_connections=MAX_PARALLEL, retries={"total_max_attempts": 1}))      # không gọi lại
    return measure(client, argv[0], argv[1], int(argv[2]) if argv[0] == "load" else None)


def measure(client, part, lake, n=None):
    if part == "cold":
        rows, _ = run(client, events(lake, MAX_PARALLEL, {MODEL}), MAX_PARALLEL)
        rows = [r for r in rows if r["cold"]]
        print(f"{len(rows)}/{MAX_PARALLEL} lần nguội")
        if rows:
            save(part, {"rows": rows})
        return None
    if part == "warm":
        out, kept = {}, {}
        for name, models, n in (("DenseNet-121", {MODEL}, 100), ("bốn mô hình", None, 30)):
            ev = events(lake, n, models)
            run(client, ev[:1], 1)                                     # làm nóng, không tính
            rows, _ = run(client, ev, 1)
            kept[name] = [r for r in rows if not r["cold"]]
            out[name] = summary(kept[name])
        return save(part, {"summary": out, "rows": kept})
    rows, wall = run(client, events(lake, n, {MODEL}), 3)
    if len(rows) != n:
        raise RuntimeError(f"chỉ có {len(rows)} ảnh")
    return save(part, {"summary": {f"{n} ảnh": {**summary(rows), "wall_s": wall, "images_per_min": 60 * n / wall, "cold": sum(r["cold"] for r in rows)}},
                       "rows": rows})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
