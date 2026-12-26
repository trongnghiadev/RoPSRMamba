"""Phát lại lượt khám trên máy: tải ảnh theo lịch → ingest → POST /predict → suy luận → MongoDB, Redis (đề tài §6.15.1).

Ingest, API, hàm suy luận và bộ phát hiện drift là mã thật; S3 là một thư mục tạm, SQS là hàng đợi trong bộ nhớ (queues.py), nên thông
lượng và độ trễ đo được là của máy này, không phải của Lambda. Ghi vào database `rop_replay` và Redis số 14, không đụng `rop_ops`.
"""
import hashlib
import json
import logging
import math
import os
import statistics
import threading
import time
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

os.environ.setdefault("ROP_API_AUTOSTART", "0")
import cv2  # noqa: E402
import redis  # noqa: E402
from bson.int64 import Int64  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from services.api.app import auth  # noqa: E402
from services.api.app.cache import Cache  # noqa: E402
from services.api.app.locks import Lock  # noqa: E402
from services.api.app.main import create_app  # noqa: E402
from services.inference import drift, handler, live, worker  # noqa: E402
from services.inference.models import Models  # noqa: E402
from services.ingest import handler as ingest  # noqa: E402
from services.ropctl.files import FolderS3, LakeStore, content  # noqa: E402
from services.ropctl.queues import LocalQueue  # noqa: E402

log = logging.getLogger("ropctl")
DB, REDIS_DB, BUCKET = "rop_replay", 14, "replay"
LOCK_TTL = 300_000
MASK = 0x1FF7 | 1 << 14                    # bác sĩ, thêm ORG_STATS_VIEW để đọc bộ đếm
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Busy(SystemExit):
    pass


def own_redis(url):
    """Đổi địa chỉ sang Redis số REDIS_DB. `clean` xóa key, nên địa chỉ nào không chắc chắn trỏ đúng số đó thì từ chối."""
    u = urlsplit(url)
    if u.scheme not in ("redis", "rediss"):
        raise SystemExit(f"chỉ nhận địa chỉ redis:// hoặc rediss://, không phải {u.scheme}://")
    query = urlencode([(k, v) for k, v in parse_qsl(u.query) if k != "db"])
    url = urlunsplit((u.scheme, u.netloc, f"/{REDIS_DB}", query, ""))
    if redis.ConnectionPool.from_url(url).connection_kwargs.get("db") != REDIS_DB:
        raise SystemExit(f"không trỏ được tới Redis số {REDIS_DB}")
    return url


class Locks:
    """`lock:replay:{org}` cho từng đơn vị, gia hạn mỗi ttl/3. `lost` bật khi mất khóa: phải dừng, vì phiên khác có thể đang xóa dữ liệu."""

    def __init__(self, r, orgs, ttl=LOCK_TTL):
        self.locks, self.ttl = [Lock(r, f"replay:{o}", ttl) for o in sorted(orgs)], ttl
        self.lost, self.stop = threading.Event(), threading.Event()

    def __enter__(self):
        held = []
        for lk in self.locks:
            if lk.acquire() is None:
                for h in held:
                    h.release()
                raise Busy(f"{lk.name} đang được phiên khác phát lại")
            held.append(lk)
        self.thread = threading.Thread(target=self._beat, daemon=True)
        self.thread.start()
        return self

    def _beat(self):
        while not self.stop.wait(self.ttl / 3000):
            try:
                if not all(lk.extend() for lk in self.locks):
                    self.lost.set()
                    return
            except redis.RedisError:
                log.warning("chưa gia hạn được khóa, sẽ thử lại")

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        for lk in self.locks:
            try:
                lk.release()
            except redis.RedisError:
                pass                                              # khóa tự hết hạn


def clean(db, r, orgs):
    """Xóa kết quả lần phát lại trước của đúng các đơn vị này."""
    q = {"org_id": {"$in": list(orgs)}}
    for c in ("images", "jobs", "predictions"):
        db[c].delete_many(q)
    for o in orgs:
        for pattern in (f"live:{{{o}}}:*", f"drift:{{{o}}}:*", f"pred:{o}:*"):
            for k in r.scan_iter(pattern, count=1000):
                r.delete(k)


def prepare(db, r, orgs, model):
    others = {k.removeprefix("lock:replay:") for k in r.scan_iter("lock:replay:*", count=1000)} - set(orgs)
    if others and db.models.find_one({"_id": {"$ne": model["_id"]}}):         # mọi phiên dùng chung mô hình active
        raise Busy(f"{', '.join(sorted(others))} đang được phát lại bằng mô hình khác")
    seed(db, orgs, model)


def seed(db, orgs, model):
    """Collection kèm validator, mô hình active và một người dùng cho mỗi đơn vị."""
    with open(os.path.join(ROOT, "seed", "validators.json"), encoding="utf-8") as f:
        v = json.load(f)
    have = set(db.list_collection_names())
    for c in {"images", "jobs", "predictions", "models"} - have:
        db.create_collection(c, validator={"$jsonSchema": v[c]}, validationLevel="strict")
    db.predictions.create_index([("image_id", 1), ("model_version", 1)], unique=True)
    db.models.delete_many({"_id": {"$ne": model["_id"]}})
    db.models.replace_one({"_id": model["_id"]}, model, upsert=True)
    for o in orgs:
        db.users.replace_one({"_id": f"replay_{o}"}, {"org_id": o, "effective_mask": Int64(MASK), "perm_version": 1, "status": "active"}, upsert=True)


def load_model(lake, name):
    """Document `models` từ gói đã đăng ký ở <lake>/models/<name>/<phiên bản>/."""
    base = os.path.join(lake, "models", name)
    versions = sorted(os.listdir(base)) if os.path.isdir(base) else []
    if len(versions) != 1:
        raise SystemExit(f"cần đúng một phiên bản của {name} trong {base}, đang có {len(versions)}")
    with open(os.path.join(base, versions[0], "_manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    return {"_id": f"{name}:{versions[0]}", **{k: m[k] for k in ("model_name", "model_version", "onnx_file", "onnx_sha256", "data_version")},
            "metrics": {}, "status": "active", "uploaded_by": "replay", "activated_by": "replay-2", "simulated": False}


def percentiles(xs):
    xs = sorted(xs)
    at = lambda q: round(xs[min(len(xs) - 1, math.ceil(q * len(xs)) - 1)], 2)        # noqa: E731
    return {"p50": round(statistics.median(xs), 2), "p95": at(0.95), "max": round(xs[-1], 2)} if xs else None


class Replay:
    """`infer(event)` như handler.infer; test thay bằng hàm giả. `sleep` nhận số giây."""

    def __init__(self, items, infer, model, root, raw, mongo_uri, redis_url, baseline=None, ingest_workers=2, infer_workers=3, lock_ttl=LOCK_TTL):
        self.items, self.infer, self.model, self.raw, self.lock_ttl = items, infer, model, raw, lock_ttl
        self.orgs = sorted({x.org for x in items})
        self.workers = ingest_workers, infer_workers
        self.mongo_uri, self.db = mongo_uri, MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)[DB]
        self.redis_url = own_redis(redis_url)
        self.cache = Cache(self.redis_url, timeout=2)
        self.s3, self.monitor = FolderS3(root), drift.Monitor(self.cache, baseline) if baseline else None
        self.sent, self.pending, self.guard = {}, [], threading.Lock()                     # key → (ảnh, giờ tải lên, _id)
        self.rejected, self.refused = [], []

    # ---------- các hàm đóng vai Lambda

    def alive(self):
        if self.locks.lost.is_set():
            raise SystemExit("mất khóa phát lại, dừng để không ghi lẫn với phiên khác")

    def on_ingest(self, event):
        if self.locks.lost.is_set():
            raise RuntimeError("mất khóa")
        out = ingest.handle(event, self.s3, self.db.images)
        bad = {f["itemIdentifier"] for f in out["batchItemFailures"]}
        keys = [k for m in event["Records"] if m["messageId"] not in bad for _, k in ingest.records(m["body"])]
        with self.guard:
            self.pending += keys
        return out

    def on_infer(self, event):
        if self.locks.lost.is_set():
            raise RuntimeError("mất khóa")
        return worker.handle(event, self.db, self.cache, self.infer, drift=self.monitor)

    # ---------- phía người dùng

    def upload(self, item):
        data, key = content(item, self.raw), item.key
        self.sent[key] = (item, time.time(), hashlib.sha256(data).hexdigest())
        self.s3.put_object(BUCKET, key, data, Metadata={"case-id": item.case_id})
        self.uploads.send([{"Records": [{"eventName": "ObjectCreated:Put", "s3": {"bucket": {"name": BUCKET}, "object": {"key": quote_plus(key)}}}]}])

    def submit(self):
        """Gửi suy luận cho các ảnh vừa vào MongoDB, mỗi yêu cầu tối đa 20 ảnh của một đơn vị."""
        with self.guard:
            keys, self.pending = self.pending, []
        if not keys:
            return
        there = {d["_id"] for d in self.db.images.find({"_id": {"$in": [self.sent[k][2] for k in keys]}}, {"_id": 1})}
        self.rejected += [k for k in keys if self.sent[k][2] not in there]
        for org in self.orgs:
            ids = [self.sent[k][2] for k in keys if self.sent[k][0].org == org and self.sent[k][0].infer and self.sent[k][2] in there]
            for i in range(0, len(ids), 20):
                r = self.api.post("/predict", headers=self.head[org], json={"image_ids": ids[i:i + 20]})
                if r.status_code != 202:
                    log.error("%s: /predict trả %s %s", org, r.status_code, r.text)
                    self.refused += ids[i:i + 20]

    def show(self, t0):
        parts = []
        for org in self.orgs:
            r = self.api.get(f"/orgs/{org}/live", headers=self.head[org])
            if r.status_code == 200:
                x = r.json()
                parts.append(f"{org[4:]} {x['total']['done']} xong, {x['total']['rop']} ROP, chờ {x['waiting']}" + (", DRIFT" if x["drift_now"] else ""))
        print(f"{time.time() - t0:6.0f} s  tải {len(self.sent)}/{len(self.items)}  " + " | ".join(parts), flush=True)

    def run(self, every=5.0, drain=600):
        self.db.command("ping")
        self.cache.r.ping()                                       # bộ đếm và khóa đều cần Redis: không có thì dừng ngay
        with Locks(self.cache.r, self.orgs, self.lock_ttl) as locks:
            clean(self.db, self.cache.r, self.orgs)
            prepare(self.db, self.cache.r, self.orgs, self.model)
            self.locks = locks
            self.uploads, self.jobs = LocalQueue(self.on_ingest, self.workers[0]), LocalQueue(self.on_infer, self.workers[1])
            self.api = TestClient(create_app(self.mongo_uri, DB, self.redis_url, rate_limit=10 ** 9, queue=self.jobs))
            self.head = {o: {"Authorization": "Bearer " + auth.mint(f"replay_{o}", 1, 7 * 86400)} for o in self.orgs}
            try:
                return self._play(every, drain)
            finally:
                self.uploads.close()
                self.jobs.close()

    def _play(self, every, drain):
        t0 = shown = time.time()
        late = 0.0
        for item in self.items:
            while (wait := t0 + item.at - time.time()) > 0:
                self._tick()
                time.sleep(min(wait, 0.2))
                if time.time() - shown >= every:
                    self.show(t0)
                    shown = time.time()
            late = max(late, -wait)
            self.upload(item)
            self._tick()
            if time.time() - shown >= every:
                self.show(t0)
                shown = time.time()
        sent = time.time() - t0
        end, idle = time.time() + drain, False
        while not idle and time.time() < end:
            idle = self.uploads.wait_idle(0.2)
            self._tick()                                     # ảnh vừa nạp xong được gửi suy luận rồi mới xét hàng đợi sau
            idle = idle and not self.pending and self.jobs.wait_idle(0.2)
            if time.time() - shown >= every:
                self.show(t0)
                shown = time.time()
        self.show(t0)
        return self.report(t0, sent, late, idle)

    def _tick(self):
        self.alive()
        self.submit()

    def report(self, t0, sent, late, drained):
        preds = {}
        for p in self.db.predictions.find({"org_id": {"$in": self.orgs}}, {"image_id": 1, "org_id": 1, "pred": 1, "flags": 1, "created_at": 1}):
            preds[p["image_id"]] = p
        at = lambda p: p["created_at"].replace(tzinfo=timezone.utc).timestamp()          # noqa: E731
        orgs, waits, wanted = {}, [], set()
        for org in self.orgs:
            mine = [(x, t, i) for x, t, i in self.sent.values() if x.org == org]
            ask = {i for x, _, i in mine if x.infer}
            wanted |= ask
            got = sorted((preds[i] for i in ask if i in preds), key=at)
            first = {}
            for _, t, i in mine:
                first[i] = min(t, first.get(i, t))
            w = [at(p) - first[p["image_id"]] for p in got]
            waits += w
            # key hết hạn sau live.TTL: phiên dài hơn thì tổng còn lại không so được với MongoDB
            counted = None if time.time() - t0 > live.TTL else sum(int(self.cache.r.hget(k, "done") or 0) for k in self.cache.r.scan_iter(f"live:{{{org}}}:*", count=1000))
            orgs[org] = {"uploaded": len(mine), "asked": len(ask), "predicted": len(got), "rop": sum(p["pred"] == "rop" for p in got),
                         "live_done": counted, "latency_s": percentiles(w), "monitored": bool(self.monitor and org in self.monitor.orgs)}
            broken = {i: x.incident for x, _, i in mine if x.incident}
            if orgs[org]["monitored"]:
                orgs[org]["false_alarm_images"] = sum("drift" in p["flags"] and p["image_id"] not in broken for p in got[:self._first(got, broken)])
            if broken:
                k = self._first(got, broken)
                on = ["drift" in p["flags"] for p in got]
                # chỉ tính lần báo mới bật sau sự cố; báo đã bật từ trước không phải là phát hiện
                hit = next((n for n in range(max(k, 1), len(got)) if on[n] and not on[n - 1]), None)
                orgs[org]["incident"] = {"kind": next(iter(broken.values())), "images": sum(p["image_id"] in broken for p in got),
                                         "alarm_already_on": k > 0 and k < len(on) and on[k - 1],
                                         "detected_after": None if hit is None else sum(p["image_id"] in broken for p in got[k:hit + 1])}
        busy = max((at(p) for p in preds.values()), default=t0) - t0
        return {"started_at": datetime.fromtimestamp(t0, timezone.utc).isoformat(), "model": self.model["_id"], "drained": drained,
                "upload_s": round(sent, 1), "total_s": round(busy, 1), "upload_late_max_s": round(late, 2),
                "images_per_min": round(60 * len(preds) / busy, 1) if busy > 0 else None, "latency_s": percentiles(waits),
                "queue_peak": {"ingest": self.uploads.peak, "infer": self.jobs.peak}, "dlq": {"ingest": len(self.uploads.dead), "infer": len(self.jobs.dead)},
                "rejected": len(self.rejected), "refused": len(self.refused), "missing": len(wanted - set(preds)), "orgs": orgs}

    @staticmethod
    def _first(got, broken):
        return next((n for n, p in enumerate(got) if p["image_id"] in broken), len(got))


def onnx(root, lake, model, cache_dir, threads=2):
    """handler.infer với mô hình đã nạp sẵn, dùng chung cho mọi luồng."""
    cv2.setNumThreads(1)
    m = Models(LakeStore(root, lake), handler.PREPROCESS_VERSION, cache_dir, threads)
    m.load([(model["_id"], model["onnx_sha256"])])
    return lambda e: handler.infer(e, m)
