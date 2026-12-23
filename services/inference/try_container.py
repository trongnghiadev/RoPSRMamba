"""Chạy image suy luận trong container giới hạn như Lambda (3 GB, 2 CPU, chỉ /tmp ghi được, không phải root) và kiểm kết quả.

    python -m services.inference.try_container tiny            ảnh tổng hợp, mô hình tí hon (CI dùng), cần onnx
    python -m services.inference.try_container real work/lake  32 ảnh val, bốn mô hình đã đăng ký, so với J5 và val_onnx.csv
"""
import collections
import csv
import glob
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

IMAGE = os.environ.get("INFERENCE_IMAGE", "rop-inference:0.1")
N, TOL = 32, 1e-4


class Container:
    def __init__(self, mounts, env=None, network=None):
        vols = [a for src, dst in mounts for a in ("-v", f"{os.path.abspath(src)}:/lake/{dst}:{'rw' if dst == 'outputs' else 'ro'}")]
        more = [a for k, v in (env or {}).items() for a in ("-e", f"{k}={v}")] + (["--network", network] if network else [])
        self.id = subprocess.run(
            ["docker", "run", "-d", "--rm", "--read-only", "--tmpfs", "/tmp:size=512m,mode=1777", "--memory", "3g", "--cpuset-cpus", "0,1",
             "--user", "1000:1000", "--cap-drop", "ALL", "-e", "LAKE_DIR=/lake", "-p", "127.0.0.1::8080", *vols, *more, IMAGE],
            check=True, capture_output=True, text=True).stdout.strip()

    def __enter__(self):
        port = subprocess.run(["docker", "port", self.id, "8080"], check=True, capture_output=True, text=True).stdout.split(":")[-1].strip()
        self.url = f"http://127.0.0.1:{port}/2015-03-31/functions/function/invocations"
        return self

    def __exit__(self, *_):
        subprocess.run(["docker", "stop", "-t", "2", self.id], capture_output=True)

    def __call__(self, event):
        for k in range(20):
            try:
                with urllib.request.urlopen(urllib.request.Request(self.url, json.dumps(event).encode()), timeout=120) as r:
                    return json.load(r)
            except (ConnectionError, urllib.error.URLError):       # bộ giả lập chưa mở cổng
                if k == 19:
                    raise
                time.sleep(0.5)

    def logs(self):
        r = subprocess.run(["docker", "logs", self.id], capture_output=True, text=True, encoding="utf-8")
        return (r.stdout + r.stderr)[-3000:]


def ok(cond, what):
    print(("đạt  " if cond else "HỎNG ") + what, flush=True)
    if not cond:
        raise SystemExit(1)


def telemetry_off():
    env = subprocess.run(["docker", "inspect", "-f", "{{json .Config.Env}}", IMAGE], check=True, capture_output=True, text=True).stdout
    ok("ORT_DISABLE_TELEMETRY=1" in json.loads(env), "ONNX Runtime không gửi telemetry")


def tiny():
    from services.inference.tests.fixtures import add_image, add_model, fundus
    from spark.preprocess.transform import preprocess
    with tempfile.TemporaryDirectory() as lake:
        m, data = add_model(lake), fundus()
        key, bad = add_image(lake, data), add_image(lake, b"khong phai anh")
        for d, _, fs in os.walk(lake):                             # container chạy bằng người dùng khác
            os.chmod(d, 0o755)
            for f in fs:
                os.chmod(os.path.join(d, f), 0o644)
        with Container([(lake, "")]) as c:
            a, b = c({"image_key": key, "models": [m]}), c({"image_key": key, "models": [m]})
            if "models" not in a:
                print(a, c.logs())
            ok(a.get("silver_sha256") == hashlib.sha256(preprocess(data)["png"]).hexdigest(), "ảnh sau tiền xử lý giống J5")
            ok(a["models"][0]["logit"] > 0.1 and a["models"] == b["models"], "logit đúng dấu, gọi lại giống nhau")
            ok((a["cold"], a["downloads"], b["cold"], b["downloads"]) == (True, 1, False, 0), "lần hai không tải lại mô hình")
            ok(c({"image_key": bad, "models": [m]}).get("error") == "decode_failed", "ảnh hỏng là kết quả, không phải lỗi")
            wrong = c({"image_key": key, "models": [{**m, "onnx_sha256": "0" * 64}]})
            ok(wrong.get("errorType") == "ValueError", "từ chối mô hình sai SHA256")
            ok("models" in c({"image_key": key, "models": [m]}), "sau lỗi vẫn phục vụ tiếp")


def sample(images, ids, n):
    """n ảnh rải đều nguồn × nhãn, thứ tự theo SHA256 nên lần nào cũng như nhau."""
    cells = {}
    for i in sorted(ids):
        cells.setdefault((images[i]["source"], images[i]["labels"]["unified"]["rop_binary"]), []).append(i)
    out, k = [], 0
    while len(out) < min(n, len(ids)):
        out += [c[k] for _, c in sorted(cells.items()) if k < len(c)]
        k += 1
    return out[:n]


def prob(z):
    return 1 / (1 + math.exp(-z))


def bronze(doc, folder, raw="data/raw"):
    """Ghi ảnh gốc đã xóa metadata (như Lambda ingest) vào `folder`, trả key ở objects/bronze/."""
    from services.ingest import imaging
    from spark.qc.paths import local_path
    with open(local_path(raw, doc["source"], doc["source_path"]), "rb") as f:
        data = f.read()
    fmt, *_ = imaging.inspect(data)
    name = f"{doc['_id']}.{imaging.EXT[fmt]}"
    with open(os.path.join(folder, name), "wb") as f:
        f.write(imaging.strip_metadata(data, fmt))
    return f"objects/bronze/{name}"


def load_real(lake, seed="seed/rop_ops/images.ndjson"):
    """(mô hình đã đăng ký, logit val đã đo theo mô hình, metadata ảnh)."""
    models, want = [], {}
    for p in sorted(glob.glob(f"{lake}/models/*/*/_manifest.json")):
        m = json.load(open(p, encoding="utf-8"))
        model_id = f"{m['model_name']}:{m['model_version']}"
        models.append({"id": model_id, "onnx_sha256": m["onnx_sha256"]})
        path = f"{lake}/landing/_colab/kind=model/dv={m['data_version']}/model={m['model_name']}/version={m['model_version']}/val_onnx.csv"
        with open(path, encoding="utf-8", newline="") as f:
            want[model_id] = {i: float(z) for sha, i, z in csv.reader(f) if sha == m["onnx_sha256"]}
    with open(seed, encoding="utf-8") as f:
        images = {d["_id"]: d for d in map(json.loads, f)}
    return models, want, images


def real(lake):
    models, want, images = load_real(lake)
    ids = sample(images, set.intersection(*(set(v) for v in want.values())), N)
    with tempfile.TemporaryDirectory() as tmp:
        keys = {i: bronze(images[i], tmp) for i in ids}
        with Container([(tmp, "objects/bronze"), (f"{lake}/models", "models")]) as c:
            res, wall = [], []
            for i in ids:
                t = time.perf_counter()
                res.append(c({"image_key": keys[i], "models": models}))
                wall.append(time.perf_counter() - t)
                if "silver_sha256" not in res[-1]:
                    print(res[-1], c.logs())
                    raise SystemExit(1)
            mem = subprocess.run(["docker", "exec", c.id, "cat", "/sys/fs/cgroup/memory.peak"], capture_output=True, text=True).stdout.strip()
    same = 0
    for i, r in zip(ids, res):
        with open(f"{lake}/objects/silver/pv={r['preprocess_version']}/{i}.png", "rb") as f:
            same += hashlib.sha256(f.read()).hexdigest() == r["silver_sha256"]
    print(f"{len(ids)} ảnh, nguồn × nhãn:", {str(k): n for k, n in sorted(collections.Counter(
        (images[i]["source"], images[i]["labels"]["unified"]["rop_binary"]) for i in ids).items())})
    print("lần đầu:", res[0]["ms"], f"tổng {wall[0]:.1f} s")
    print("trung vị các lần sau (ms):", {k: statistics.median(r["ms"][k] for r in res[1:]) for k in res[0]["ms"]},
          f"tổng {statistics.median(wall[1:]):.2f} s; bộ nhớ đỉnh {int(mem or 0) / 2**20:.0f} MB (gồm /tmp)")
    ok(same == len(ids), f"PNG trùng J5: {same}/{len(ids)}")
    for k, m in enumerate(models):
        pairs = [(r["models"][k]["logit"], want[m["id"]][i]) for i, r in zip(ids, res)]
        d, dz = max(abs(prob(a) - prob(b)) for a, b in pairs), max(abs(a - b) for a, b in pairs)
        ok(d < TOL, f"{m['id']}: lệch tối đa {d:.1e} theo xác suất, {dz:.1e} theo logit")
    ok(res[0]["downloads"] == len(models) and not any(r["downloads"] for r in res[1:]), "chỉ tải mô hình ở lần đầu")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["tiny"]:
        telemetry_off()
        tiny()
    elif len(sys.argv) == 3 and sys.argv[1] == "real":
        real(sys.argv[2])
    else:
        sys.exit(__doc__)
