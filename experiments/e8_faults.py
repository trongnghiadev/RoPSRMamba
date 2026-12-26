"""E8: tiêm lỗi (đề tài §7.1). Dữ liệu tổng hợp, database nháp `rop_e8*` và Redis DB 11; không đụng `rop_ops`.

    python -m experiments.e8_faults lambda     # giết hàm nạp ảnh, dự đoán, Grad-CAM ở từng lệnh ghi
    python -m experiments.e8_faults images     # ảnh hỏng nằm chung lô với ảnh tốt
    python -m experiments.e8_faults colab      # giết phiên huấn luyện, chạy tiếp từ checkpoint (cần torch)

Phần `lambda`: tiến trình con chạy đúng mã xử lý tin của hệ thống và chết đột ngột (`os._exit`) ngay trước hoặc ngay sau lệnh ghi thứ k vào
MongoDB, S3 (thư mục cục bộ) hay Redis. Tin được giao lại như SQS, rồi trạng thái cuối được so với lần chạy không lỗi. Mọi k đều được thử, nên không phụ
thuộc may rủi lúc giết. Phần Spark ở `experiments/e8_spark.py`. Kết quả ghi vào `work/e8/<phần>.json`.
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import redis
from pymongo import MongoClient, monitoring

MONGO = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017/?directConnection=true")
REDIS, DB, OUT = "redis://127.0.0.1:6379/11", "rop_e8", "work/e8"
DEAD, WRITES = 137, ("insert", "update", "delete", "findAndModify")
KINDS = ("ingest", "predict", "gradcam")
MV, ORG = "pooled:v1", "o"


class Crash(monitoring.CommandListener):
    """Đếm lệnh ghi; tới lệnh thứ `at` thì chết, `when`: "trước" khi gửi hay "sau" khi đã ghi xong. `at` = 0 thì chỉ đếm."""

    def __init__(self, at=0, when="trước", die=os._exit):
        self.at, self.when, self.die, self.seen = at, when, die, []

    def before(self, name):
        self.seen.append(name)
        if len(self.seen) == self.at and self.when == "trước":
            self.die(DEAD)

    def after(self):
        if len(self.seen) == self.at and self.when == "sau":
            self.die(DEAD)

    def wrap(self, name, fn):
        def run(*a, **kw):
            self.before(name)
            out = fn(*a, **kw)
            self.after()
            return out
        return run

    # PyMongo gọi `started` trước khi gửi lệnh và `succeeded` khi máy chủ đã trả lời
    def started(self, e):
        if e.command_name in WRITES:
            self.before(f"MongoDB {e.command_name} {e.command.get(e.command_name)}")

    def succeeded(self, e):
        if e.command_name in WRITES:
            self.after()

    def failed(self, e):
        pass


class FolderS3:
    """S3 bằng thư mục. PUT của S3 trọn vẹn hoặc không có gì, nên ghi tệp tạm rồi đổi tên."""

    def __init__(self, root):
        self.root = root

    def get_object(self, Bucket, Key):
        with open(os.path.join(self.root, Key), "rb") as f:
            body = f.read()
        meta = {}
        if os.path.exists(os.path.join(self.root, Key) + ".meta"):
            with open(os.path.join(self.root, Key) + ".meta", encoding="utf-8") as f:
                meta = json.load(f)
        return {"Body": io.BytesIO(body), "Metadata": meta}

    def put_object(self, Bucket, Key, Body, ContentType=None):
        path = os.path.join(self.root, Key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "wb") as f:
            f.write(Body)
        os.replace(path + ".tmp", path)


def fundus(seed=0, fmt="JPEG", size=(320, 240)):
    """Ảnh tổng hợp giống ảnh đáy mắt; mỗi `seed` một nội dung khác."""
    import numpy as np
    from PIL import Image
    h, w = size[1], size[0]
    y, x = np.mgrid[:h, :w]
    img = np.random.default_rng(seed).integers(0, 40, (h, w, 3))
    img[..., 0] += 130 + seed % 50
    img[(x - w / 2) ** 2 + (y - h / 2) ** 2 > (0.45 * h) ** 2] = 0
    buf = io.BytesIO()
    Image.fromarray(img.astype(np.uint8)).save(buf, fmt, **({"quality": 90} if fmt == "JPEG" else {}))
    return buf.getvalue()


def s3_event(*keys):
    return {"Records": [{"messageId": f"m{i}", "body": json.dumps({"Records": [
        {"eventName": "ObjectCreated:Put", "s3": {"bucket": {"name": "lake"}, "object": {"key": k}}}]})} for i, k in enumerate(keys)]}


def infer_event(ids, task=None, receive=1):
    body = {"job_id": "j", "model_version": MV, **({"task": task} if task else {})}
    return {"Records": [{"messageId": i, "body": json.dumps({**body, "image_id": i}), "attributes": {"ApproximateReceiveCount": str(receive)}} for i in ids]}


# ---------- tiến trình bị giết ----------

def handler_for(kind, root, db_name, redis_key, crash):
    """Hàm xử lý sự kiện của hệ thống, nối vào MongoDB, Redis và thư mục thử, có gắn điểm chết."""
    db = MongoClient(MONGO, event_listeners=[crash], serverSelectionTimeoutMS=5000)[db_name]
    if kind == "ingest":
        from services.ingest import handler
        s3 = FolderS3(root)
        s3.put_object = crash.wrap("S3 put", s3.put_object)
        return lambda ev: handler.handle(ev, s3, db.images)
    from services.api.app.cache import Cache
    from services.inference import handler, worker
    from services.inference.models import DirStore, Models
    cache = Cache(REDIS, timeout=5)
    send = cache.r.execute_command
    cache.r.execute_command = lambda *a, **kw: crash.wrap(f"Redis {a[0]}", send)(*prefixed(a, redis_key), **kw)
    models = Models(DirStore(root), handler.PREPROCESS_VERSION, cache_dir=os.path.join(root, "tmp"), threads=1)
    s3 = FolderS3(root)
    write = crash.wrap("S3 put", lambda key, data, ct: s3.put_object("lake", key, data, ct))
    if kind == "sweep":
        return lambda ev: worker.sweep(db, cache)
    return lambda ev: worker.handle(ev, db, cache, lambda e: handler.infer(e, models), lambda e: handler.explain(e, models), write)


def prefixed(args, prefix):
    """Thêm tiền tố vào key Redis để các lần thử chạy cùng lúc không đụng nhau."""
    if args[0] == "DEL":
        return (args[0], *(prefix + k for k in args[1:]))
    if args[0] == "EVALSHA":
        n = int(args[2])
        return (*args[:3], *(prefix + k for k in args[3:3 + n]), *args[3 + n:])
    return args


def child(argv):
    kind, root, db_name, at, when, event = argv
    crash = Crash(int(at), when)
    res = handler_for(kind, root, db_name, db_name + ":", crash)(json.loads(event))
    print(json.dumps({"seen": crash.seen, "result": res}))


def spawn(kind, root, db_name, event, at=0, when="trước"):
    """Trả (đã chết?, kết quả). Chết vì lý do khác với điểm đã đặt là lỗi của thí nghiệm."""
    p = subprocess.run([sys.executable, "-X", "utf8", "-m", "experiments.e8_faults", "child", kind, root, db_name, str(at), when, json.dumps(event)],
                       capture_output=True, text=True, encoding="utf-8")
    if p.returncode == DEAD:
        return True, None
    if p.returncode:
        raise RuntimeError(p.stderr[-3000:])
    return False, json.loads(p.stdout.splitlines()[-1])


# ---------- một lần thử ----------

class Lab:
    """Database, thư mục và tiền tố Redis riêng cho một lần thử."""

    def __init__(self, base, name):
        self.name, self.root = f"{DB}_{name}", os.path.join(base, name)
        self.cl, self.r = MongoClient(MONGO), redis.Redis.from_url(REDIS, decode_responses=True)
        self.db = self.cl[self.name]

    def __enter__(self):
        self.cl.drop_database(self.name)
        with open("seed/validators.json", encoding="utf-8") as f:
            rules = json.load(f)
        for c in ("images", "jobs", "predictions", "models"):
            self.db.create_collection(c, validator={"$jsonSchema": rules[c]}, validationLevel="strict")
        self.db.predictions.create_index([("image_id", 1), ("model_version", 1)], unique=True)
        return self

    def __exit__(self, *_):
        self.cl.drop_database(self.name)
        for k in self.r.scan_iter(self.name + ":*"):
            self.r.delete(k)
        self.cl.close()

    def seed(self, kind):
        """Trả sự kiện của lần thử: bốn tin nạp ảnh, ba tin dự đoán (một ảnh hỏng) hoặc một tin Grad-CAM."""
        s3 = FolderS3(self.root)
        if kind == "ingest":
            files = {"landing/source=farfum/a.jpg": fundus(1), "landing/source=farfum/b.png": fundus(2, "PNG"),
                     "landing/source=hvdropdb/a_lap_lai.jpg": fundus(1), "landing/source=upload/u1.jpg": fundus(3)}
            for k, b in files.items():
                s3.put_object("lake", k, b)
            with open(os.path.join(self.root, "landing/source=upload/u1.jpg.meta"), "w", encoding="utf-8") as f:
                json.dump({"org-id": ORG, "case-id": "c1"}, f)
            self.db.uploads.insert_one({"_id": "u1", "status": "waiting"})
            return s3_event(*files)
        from services.ingest.handler import new_doc
        from services.inference.tests.fixtures import add_model, pooled_onnx
        m = add_model(self.root, "pooled", "v1", make=pooled_onnx)
        at = datetime.now(timezone.utc)
        ids = []
        for i, data in enumerate([fundus(1, "PNG"), fundus(2, "PNG"), b"\x89PNG hong"]):
            _id = hashlib.sha256(data).hexdigest()
            s3.put_object("lake", f"objects/bronze/{_id}.png", data)
            doc = new_doc(_id, "farfum", f"{i}.png", {}, "png", 320, 240, len(data), {k: f"s3://lake/objects/bronze/{_id}.png" for k in ("landing", "bronze", "thumb")}, at)
            self.db.images.insert_one({**doc, "org_id": ORG})
            ids.append(_id)
        self.db.models.insert_one({"_id": MV, "model_name": "pooled", "onnx_file": "model.onnx", "onnx_sha256": m["onnx_sha256"], "data_version": "dv",
                                   "metrics": {}, "status": "active", "uploaded_by": "u", "activated_by": "v", "simulated": False})
        self.job(ids)
        if kind == "predict":
            return infer_event(ids)
        dead, _ = spawn("predict", self.root, self.name, infer_event(ids[:1]))
        assert not dead
        self.db.jobs.delete_many({})
        self.job(ids[:1], task="gradcam")
        return infer_event(ids[:1], "gradcam")

    def job(self, ids, **kw):
        at = datetime.now(timezone.utc)
        self.db.jobs.insert_one({"_id": "j", "type": "infer", "org_id": ORG, "user_id": "u", "image_ids": ids, "model_version": MV, "status": "queued", "progress": 0.0,
                                 "results": [], "error": None, "created_at": at, "updated_at": at, "finished_at": None, **kw})

    def state(self):
        """Mọi thứ người dùng thấy, bỏ giờ và mã tự sinh. Danh sách chứ không phải tập hợp, để bản trùng lộ ra."""
        def clean(d):
            return {k: v for k, v in d.items() if not k.endswith("_at") or k == "also_seen_at"}

        def rows(c, drop=()):
            return sorted((json.dumps({k: v for k, v in clean(d).items() if k not in drop}, sort_keys=True, default=str) for d in self.db[c].find()))
        jobs = [json.dumps({**clean(d), "results": sorted(d["results"], key=lambda r: r["image_id"])}, sort_keys=True, default=str) for d in self.db.jobs.find()]
        files = {}
        for folder in ("objects", "outputs"):
            for dirpath, _, names in os.walk(os.path.join(self.root, folder)):
                for n in names:
                    p = os.path.join(dirpath, n)
                    with open(p, "rb") as f:
                        files[os.path.relpath(p, self.root).replace(os.sep, "/")] = hashlib.sha256(f.read()).hexdigest()
        return {"images": rows("images"), "uploads": rows("uploads"), "predictions": rows("predictions", ("_id",)), "jobs": jobs, "files": files}

    def counted(self):
        """Bộ đếm trực tiếp trong Redis: số ảnh xong và lỗi."""
        out = {"done": 0, "failed": 0}
        for k in self.r.scan_iter(self.name + ":live:*"):
            h = self.r.hgetall(k)
            for f in out:
                out[f] += int(h.get(f, 0))
        return out


def difference(got, want):
    """Bảng nào khác lần chạy không lỗi; tệp thừa hoặc thiếu trên S3 cũng tính."""
    return sorted(k for k in want if got[k] != want[k])


def redelivered(event, n):
    """Tin giao lần thứ n, có số lần nhận như SQS gửi kèm."""
    return {"Records": [{**r, "attributes": {"ApproximateReceiveCount": str(n)}} for r in event["Records"]]}


def trial(base, name, kind, kills, at, when, want=None):
    """Định giết `kills` lần ở cùng một điểm, rồi giao lại tin không giết. Lần giao sau có thể ghi ít hơn nên không tới điểm đó nữa;
    `deaths` là số lần chết thật."""
    with Lab(base, name) as lab:
        event = lab.seed(kind)
        deaths = 0
        for n in range(kills):
            dead, _ = spawn(kind, lab.root, lab.name, redelivered(event, n + 1), at, when)
            if not dead and n == 0:
                raise RuntimeError(f"{name}: không chết ở điểm {at} {when}")
            deaths += dead
            if not dead:
                break
        after_death = lab.state()
        dead, out = spawn(kind, lab.root, lab.name, redelivered(event, kills + 1))
        if dead:
            raise RuntimeError(f"{name}: chết khi không đặt điểm giết")
        end = lab.state()
        again = spawn(kind, lab.root, lab.name, event)[1]
        return {"kind": kind, "at": at, "when": when, "deaths": deaths, "seen": out["seen"], "retried": out["result"]["batchItemFailures"],
                "state": end, "counted": lab.counted(), "half_done": after_death != end, "stable": lab.state() == end and not again["result"]["batchItemFailures"],
                "wrong": difference(end, want) if want else []}


def give_up(base):
    """Dự đoán chết đủ ba lần giao: tin vào DLQ, lượt dọn đóng job, chạy lại từ DLQ thì job phải xong."""
    with Lab(base, "bo_cuoc") as lab:
        event = lab.seed("predict")
        for n in range(3):
            dead, _ = spawn("predict", lab.root, lab.name, event, 1, "trước")
            assert dead
        lab.db.jobs.update_one({"_id": "j"}, {"$set": {"updated_at": datetime.now(timezone.utc) - timedelta(hours=2)}})
        spawn("sweep", lab.root, lab.name, {})
        closed = lab.db.jobs.find_one({"_id": "j"})
        spawn("predict", lab.root, lab.name, event)
        back = lab.db.jobs.find_one({"_id": "j"})
        return {"closed": closed["status"], "closed_errors": sorted({r["error"] for r in closed["results"]}),
                "redriven": sorted(str(r["error"]) for r in back["results"]), "predictions": lab.db.predictions.count_documents({})}


def run_lambda():
    r = redis.Redis.from_url(REDIS)
    if r.dbsize():
        sys.exit("Redis DB 11 đang có dữ liệu, dừng")
    out, base = {}, tempfile.mkdtemp(prefix="e8_")
    try:
        with ThreadPoolExecutor(4) as pool:
            trial(base, "nap_script", "predict", 0, 0, "trước")       # lần đầu Redis phải nạp script nên có thêm lệnh, không dùng làm chuẩn
            control = {k: trial(base, f"{k}_chuan", k, 0, 0, "trước") for k in KINDS}
            jobs = [(k, d, at, when) for k in KINDS for at in range(1, len(control[k]["seen"]) + 1) for when in ("trước", "sau") for d in (1, 2)]
            rows = list(pool.map(lambda j: trial(base, f"{j[0]}_{j[2]}_{'t' if j[3] == 'trước' else 's'}{j[1]}", j[0], j[1], j[2], j[3], control[j[0]]["state"]), jobs))
        for k in KINDS:
            mine = [x for x in rows if x["kind"] == k]
            miscount = [x for x in mine if x["counted"] != control[k]["counted"]]
            out[k] = {"writes": control[k]["seen"], "trials": len(mine), "died_twice": sum(x["deaths"] == 2 for x in mine), "wrong": [(x["at"], x["when"], x["deaths"], x["wrong"]) for x in mine if x["wrong"]],
                      "unstable": sum(not x["stable"] for x in mine), "half_done": sum(x["half_done"] for x in mine),
                      "counter_expected": control[k]["counted"], "counter_off": [(x["at"], x["when"], x["deaths"], x["counted"]) for x in miscount]}
        out["give_up"] = give_up(base)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return out


# ---------- ảnh hỏng ----------

def damages(data):
    """(tên, nội dung sau khi hỏng). Các kiểu hay gặp: tải dở, mất khối, đổi bit, sai loại tệp."""
    n = len(data)

    def flip(at):
        b = bytearray(data)
        b[at] ^= 0x10
        return bytes(b)
    return [("rỗng", b""), ("trang HTML", b"<html><body>403</body></html>"), *((f"cụt còn {p}%", data[:n * p // 100]) for p in (10, 50, 90)), ("mất byte cuối", data[:-1]),
            ("mất khối 4 KB ở giữa", data[:n // 2] + bytes(min(4096, n // 4)) + data[n // 2 + min(4096, n // 4):]),
            *((f"đổi một bit ở {p}%", flip(n * p // 100)) for p in (25, 50, 75))]


def run_images():
    from PIL import Image
    from services.ingest import handler

    def pixels(b):
        with Image.open(io.BytesIO(b)) as im:
            return hashlib.sha256(im.convert("RGB").tobytes()).hexdigest()
    out, base = {}, tempfile.mkdtemp(prefix="e8_")
    try:
        with Lab(base, "anh_hong") as lab:
            s3, k = FolderS3(lab.root), 0
            for fmt in ("JPEG", "PNG", "TIFF"):
                for seed in range(8):
                    good = fundus(100 + seed, fmt)
                    for name, bad in damages(good):
                        k += 1
                        ok_file = fundus(10_000 + k, "PNG", (64, 48))
                        keys = [f"landing/source=farfum/{k}_hong.{fmt.lower()}", f"landing/source=farfum/{k}_tot.png"]
                        for key, b in zip(keys, (bad, ok_file)):
                            s3.put_object("lake", key, b)
                        r = handler.handle(s3_event(*keys), s3, lab.db.images)
                        doc = lab.db.images.find_one({"_id": hashlib.sha256(bad).hexdigest()})
                        kept = doc and s3.get_object("lake", doc["s3"]["bronze"].split("/", 3)[3])["Body"].read()
                        res = "trả lại hàng đợi" if r["batchItemFailures"] else "từ chối" if not doc else "nhận, ảnh y nguyên" if pixels(kept) == pixels(good) else "nhận, ảnh đã đổi"
                        row = out.setdefault(fmt, {}).setdefault(name.split(" ở ")[0] if name.startswith("đổi") else name, {})
                        row[res] = row.get(res, 0) + 1
                        if not lab.db.images.find_one({"_id": hashlib.sha256(ok_file).hexdigest()}):
                            raise RuntimeError(f"ảnh tốt đi cùng {name} không được nạp")
            total = lab.db.images.count_documents({})
            return {"batches": k, "good_images_ingested": k, "documents": total, "result": out}
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ---------- Colab mất phiên ----------

def train_child(folder, epochs):
    """Một phiên huấn luyện nhỏ. Checkpoint ghi như notebook: tệp tạm rồi đổi tên."""
    import torch
    sys.path[:0] = ["colab", "colab/tests"]
    import test_train_cnn as small
    import train_cnn as t
    path = os.path.join(folder, "last.pt")

    def load():
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            return f.read()

    def save(b):
        with open(path + ".tmp", "wb") as f:
            f.write(b)
        os.replace(path + ".tmp", path)
        print("epoch", flush=True)
    torch.set_num_threads(1)
    st = t.fit(small.net(), small.TRAIN, small.VAL, {**small.CFG, "epochs": epochs, "patience": epochs}, small.NORM, load, save, workers=0, log=lambda s: None)
    h = hashlib.sha256()
    for k in sorted(st["best"]):
        h.update(st["best"][k].numpy().tobytes())
    print(json.dumps({"weights": h.hexdigest(), "history": small.strip(st["history"]), "best_epoch": st["best_epoch"]}), flush=True)


def run_colab(epochs=60, sessions=12):
    """Giết tiến trình (TerminateProcess/SIGKILL) ở thời điểm ngẫu nhiên, chạy lại tới khi xong, so với một lần chạy liền."""
    import random
    cmd = [sys.executable, "-X", "utf8", "-m", "experiments.e8_faults", "train"]
    rng, out = random.Random(8), []
    with tempfile.TemporaryDirectory() as base:
        def whole(folder):
            os.makedirs(folder, exist_ok=True)
            p = subprocess.run([*cmd, folder, str(epochs)], capture_output=True, text=True, encoding="utf-8")
            if p.returncode:
                raise RuntimeError(p.stderr[-2000:])
            return json.loads(p.stdout.splitlines()[-1])
        want = whole(os.path.join(base, "lien"))

        def broken(n):
            folder, kills = os.path.join(base, f"ngat{n}"), []
            os.makedirs(folder)
            for _ in range(3):
                p = subprocess.Popen([*cmd, folder, str(epochs)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
                for _ in range(waits.pop()):                       # đợi vài epoch rồi giết giữa epoch sau
                    p.stdout.readline()
                time.sleep(delays.pop())
                alive = p.poll() is None
                p.kill()
                p.wait()
                kills.append(alive)
            return {"killed": sum(kills), "tmp_left": os.path.exists(os.path.join(folder, "last.pt.tmp")), "same": whole(folder) == want}
        waits, delays = [rng.randint(0, 12) for _ in range(3 * sessions)], [rng.uniform(0, 0.05) for _ in range(3 * sessions)]
        with ThreadPoolExecutor(4) as pool:
            out = list(pool.map(broken, range(sessions)))
    return {"epochs": epochs, "sessions": sessions, "kills": sum(x["killed"] for x in out), "same_as_uninterrupted": sum(x["same"] for x in out), "rows": out}


def main(argv):
    parts = {"lambda": run_lambda, "images": run_images, "colab": run_colab}
    if argv[:1] == ["child"]:
        return child(argv[1:])
    if argv[:1] == ["train"]:
        return train_child(argv[1], int(argv[2]))
    if len(argv) != 1 or argv[0] not in parts:
        sys.exit(__doc__)
    t = time.perf_counter()
    out = parts[argv[0]]()
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/{argv[0]}.json", "w", encoding="utf-8") as f:
        json.dump({"at": datetime.now(timezone.utc).isoformat(), "seconds": time.perf_counter() - t, **out}, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
