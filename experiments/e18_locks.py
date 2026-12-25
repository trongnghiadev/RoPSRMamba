"""E18: khóa phân tán (đề tài §6.14.1, §7.1). Chạy trên database nháp `rop_e18` và Redis DB 12, không đọc dữ liệu bệnh nhân.

    python -m experiments.e18_locks burst      # 10, 50, 200 yêu cầu cùng lúc vào năm tình huống
    python -m experiments.e18_locks stall      # người giữ khóa treo quá TTL
    python -m experiments.e18_locks outage     # Redis bị ngắt, Redis mất dữ liệu
    python -m experiments.e18_locks latency    # thời gian lấy khóa, số lệnh

Hai yếu tố tách riêng: khóa (không, lease trong MongoDB, Redis) và lần ghi (kiểm rồi ghi, hay ghi có điều kiện trong MongoDB). Phần có
điều kiện là mã của hệ thống: `registry.activate` và `shared_stats.charge` API đang dùng, `fenced_update` chưa có job nào gọi; phần kiểm rồi ghi viết riêng ở đây để so.
Kết quả ghi vào `work/e18/<phần>.json`.
"""
import json
import os
import statistics
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import redis
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from experiments.e12_cache import Proxy, summary
from services.api.app import registry, shared_stats
from services.api.app.cache import Cache
from services.api.app.locks import Lock, fenced_update

MONGO = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017/?directConnection=true")
REDIS, DB, OUT = "redis://127.0.0.1:6379/12", "rop_e18", "work/e18"
ROWS, WORK_S, EPS, EVENTS = 100, 0.02, 0.5, 5
LOCKS, WRITES = ("không khóa", "lease MongoDB", "khóa Redis"), ("kiểm rồi ghi", "ghi có điều kiện")


def now():
    return datetime.now(timezone.utc)


class Lease:
    """Khóa có hạn trong `locks`, giờ lấy của máy chủ MongoDB. Cùng cách gọi với `Lock`."""

    def __init__(self, coll, name, ttl_ms):
        self.coll, self.name, self.ttl_ms, self.me, self.fence = coll, name, ttl_ms, uuid.uuid4().hex, None

    def acquire(self):
        if self.take() is None:
            try:                                                           # đang có người giữ, hay chưa có document
                self.coll.insert_one({"_id": self.name, "expires_at": datetime(2000, 1, 1), "fence": 0})
            except DuplicateKeyError:
                return None
            self.take()
        return self.fence

    def take(self):
        d = self.coll.find_one_and_update({"_id": self.name, "$expr": {"$lte": ["$expires_at", "$$NOW"]}},
                                          [{"$set": {"expires_at": {"$add": ["$$NOW", self.ttl_ms]}, "holder": self.me, "fence": {"$add": ["$fence", 1]}}}],
                                          return_document=ReturnDocument.AFTER)
        self.fence = d and d["fence"]
        return self.fence

    def release(self):
        return self.coll.update_one({"_id": self.name, "holder": self.me}, {"$set": {"expires_at": datetime(2000, 1, 1)}}).modified_count == 1


class Bed:
    """Dữ liệu của năm tình huống. Mỗi yêu cầu trả (đã làm việc nặng, được nhận)."""

    def __init__(self, r=None):
        self.cl = MongoClient(MONGO, maxPoolSize=250)
        self.db, self.r = self.cl[DB], r or redis.Redis.from_url(REDIS, decode_responses=True)
        self.user = SimpleNamespace(id="u1", org_id="o1")

    def reset(self):
        self.r.flushdb()
        for c in ("locks", "state", "sink", "models", "models_loose", "audit_logs", "privacy_ledger", "loose_ledger"):
            self.db[c].delete_many({})
        self.db.models.create_index({"status": 1}, name="one_active", unique=True, partialFilterExpression={"status": "active"})
        self.db.privacy_ledger.create_index([("user_id", 1), ("month", 1)], unique=True)
        self.db.state.insert_one({"_id": "J1", "watermark": 0})
        for c in ("models", "models_loose"):
            self.db[c].insert_many([{"_id": f"m{i}", "status": "active" if i == 0 else "candidate", "registry_version": 0, "uploaded_by": "u0", "onnx_sha256": ""}
                                    for i in range(11)])
        self.db.loose_ledger.insert_one({"_id": "u1", "used": 0.0})

    def lock(self, kind, name, ttl=5000):
        return None if kind == LOCKS[0] else Lease(self.db.locks, name, ttl) if kind == LOCKS[1] else Lock(self.r, name, ttl)

    # --- phần nằm trong khóa: đọc trạng thái trước (`see`), rồi ghi (`act`). `pause` chạy giữa lần kiểm cuối
    # và lần ghi, để tiêm lỗi đúng chỗ nguy hiểm

    def see(self, what):
        if what == "job":
            d = self.db.state.find_one({"_id": "J1"})
            return d["watermark"], d.get("last_fence", 0)
        if what == "model":
            return registry.current(self.db)[1]
        return None

    def act(self, what, guarded, seen, fence, i=0, strict=True, pause=lambda: None):
        return getattr(self, what)(guarded, seen, fence, i, strict, pause)

    def job(self, guarded, seen, fence, i, strict, pause):
        seen, read = seen
        if seen >= ROWS:
            return False, False                                           # không có gì mới
        time.sleep(WORK_S)
        pause()
        new = {"watermark": ROWS}
        if not guarded:
            self.db.state.update_one({"_id": "J1"}, {"$set": new})
        elif fence is None:
            if not self.db.state.update_one({"_id": "J1", "watermark": seen}, {"$set": new}).modified_count:
                return True, False
        elif not fenced_update(self.db.state, "J1", fence, new, read if strict else None):
            return True, False
        self.db.sink.insert_many([{"row": k} for k in range(seen, ROWS)])
        return True, True

    def model(self, guarded, seen, fence, i, strict, pause):
        new = f"m{1 + i % 10}"
        if guarded:
            pause()
            try:
                registry.activate(self.db, new, "u1", seen, now())
                return True, True
            except registry.Refused:
                return False, False
        c = self.db.models_loose
        old = c.find_one({"status": "active"}, sort=[("registry_version", -1)])
        if not old or old["registry_version"] != seen:
            return False, False
        pause()
        c.update_one({"_id": old["_id"]}, {"$set": {"status": "retired"}})
        c.update_one({"_id": new}, {"$set": {"status": "active", "registry_version": seen + 1}})
        return True, True

    def eps(self, guarded, seen, fence, i, strict, pause):
        if guarded:
            pause()
            try:
                shared_stats.charge(self.db, self.user, f"r{i}", {"template": "t", "epsilon": EPS}, now())
            except registry.Refused:
                return False, False
        else:
            used = self.db.loose_ledger.find_one({"_id": "u1"})["used"]
            if used + EPS > shared_stats.BUDGET:
                return False, False
            pause()
            self.db.loose_ledger.update_one({"_id": "u1"}, {"$set": {"used": used + EPS}})
        time.sleep(WORK_S)
        return True, True

    def replay(self, guarded, seen, fence, i, strict, pause):
        if self.r.incr("active") > 1:                                      # phiên khác đang phát: cùng một lượt khám bị đếm hai lần
            self.r.incr("overlap")
        for _ in range(EVENTS):
            self.r.incr("live")
            time.sleep(WORK_S / EVENTS)
        self.r.decr("active")
        return True, True

    def fill(self, kind, i):
        """Khóa Redis: `Cache.get_or_fill` thật. Hai cách kia viết cùng khuôn: trượt thì lấy khóa, không được thì đợi."""
        did = []

        def compute():
            did.append(1)
            time.sleep(WORK_S * 5)                                         # một truy vấn chậm, 100 ms
            return {"n": 1}
        c = self.cache
        if kind == LOCKS[2]:
            c.get_or_fill("dash", 60, compute)
        elif c.get_json("dash") is None:
            lk = self.lock(kind, "fill:dash")
            while lk and lk.acquire() is None:
                time.sleep(0.05)
                if c.get_json("dash") is not None:
                    return False, True
            if lk and c.get_json("dash") is not None:                      # như `get_or_fill`: có thể người trước vừa nạp xong
                lk.release()
                return False, True
            c.set_json("dash", compute(), 60)
            if lk:
                lk.release()
        return bool(did), True

    NAME = {"job": "job:J1", "model": "model:activate", "eps": "eps:u1", "replay": "replay:o1"}

    def request(self, what, kind, guarded, i, seen=None):
        """Một yêu cầu như API: không lấy được khóa thì thôi ngay. `seen` của mô hình là số người duyệt đã thấy trước khi bấm."""
        if what == "fill":
            return self.fill(kind, i)
        lk = self.lock(kind, self.NAME[what])
        if lk and lk.acquire() is None:
            return False, False
        try:
            return self.act(what, guarded, self.see(what) if seen is None else seen, lk and lk.fence, i)
        finally:
            if lk:
                lk.release()

    def wrong(self, what, guarded, accepted):
        """Số lần sai sau một đợt; None khi tình huống này chỉ tốn công chứ không thể sai."""
        if what == "job":
            return self.db.sink.count_documents({}) // ROWS - 1
        if what == "model":
            n = self.db["models" if guarded else "models_loose"].count_documents({"status": "active"})
            return max(abs(n - 1), accepted - 1)
        if what == "eps":
            if guarded:                                                    # sổ phải khớp với số câu trả lời được nhận
                d = self.db.privacy_ledger.find_one({"user_id": "u1"})
                assert d["epsilon_used"] == EPS * len(d["queries"]) <= shared_stats.BUDGET and len(d["queries"]) >= accepted
            return max(0, accepted - round(shared_stats.BUDGET / EPS))
        if what == "replay":
            return int(self.r.get("overlap") or 0)
        assert self.cache.errors == 0
        return None


def burst(reps=5):
    bed, out = Bed(), []
    bed.cache = Cache(REDIS, timeout=5)
    with ThreadPoolExecutor(200) as pool:
        list(pool.map(lambda _: (bed.cl.admin.command("ping"), bed.r.ping(), time.sleep(0.05)), range(200)))      # mở sẵn kết nối
        for what in ("job", "model", "eps", "fill", "replay"):
            for kind in LOCKS:
                for write in WRITES if what in ("job", "model", "eps") else (None,):
                    for n in (10, 50, 200):
                        works, wrong, oks, took = [], [], [], []
                        for _ in range(reps):
                            bed.reset()
                            gate = threading.Barrier(n)

                            def one(i):
                                gate.wait()
                                t = time.perf_counter()
                                r = bed.request(what, kind, write == WRITES[1], i, 0 if what == "model" else None)
                                return *r, (time.perf_counter() - t) * 1000
                            got = list(pool.map(one, range(n)))
                            ok = sum(a for _, a, _ in got)
                            works.append(sum(w for w, _, _ in got))
                            wrong.append(bed.wrong(what, write == WRITES[1], ok))
                            oks.append(ok)
                            took += [ms for *_, ms in got]
                        out.append({"what": what, "lock": kind, "write": write, "n": n, "work_median": statistics.median(works), "work_max": max(works),
                                    "accepted_median": statistics.median(oks),
                                    "wrong_runs": None if what == "fill" else sum(w > 0 for w in wrong), "wrong_max": None if what == "fill" else max(wrong),
                                    "nobody_won": sum(k == 0 for k in oks), "runs": reps, "p95_ms": summary(took)["p95_ms"]})
    return out


# ---------- tiêm lỗi

def one_left(bed):
    """Ngân sách chỉ còn đủ cho một câu hỏi."""
    bed.db.loose_ledger.update_one({"_id": "u1"}, {"$set": {"used": shared_stats.BUDGET - EPS}})
    for k in range(3):
        shared_stats.charge(bed.db, bed.user, f"old{k}", {"template": "t", "epsilon": EPS}, now())


def count_wrong(bed, what, guarded, ok):
    return max(0, ok - 1) if what == "eps" else bed.wrong(what, guarded, ok)


def stall(bed, what, kind, guarded, order, strict, ttl=80):
    """A lấy khóa, kiểm xong thì treo quá TTL; B lấy được khóa. `order`: A chỉ tỉnh lại khi B đã xong, hoặc tỉnh lại và ghi khi B vừa kiểm xong."""
    bed.reset()
    one_left(bed)
    a, b = (bed.lock(kind, bed.NAME[what], ttl) for _ in "ab")
    wake, stuck = threading.Event(), threading.Event()
    assert a.acquire() is not None and b.acquire() is None

    def run_a():
        return bed.act(what, guarded, bed.see(what), a.fence, 1, strict, lambda: (stuck.set(), wake.wait()))[1]
    with ThreadPoolExecutor(1) as pool:
        fa = pool.submit(run_a)
        assert stuck.wait(5)
        time.sleep(ttl / 1000 + 0.02)
        assert b.acquire() is not None
        a_first = order == "A ghi trước"
        ok = bed.act(what, guarded, bed.see(what), b.fence, 2, strict, lambda: a_first and (wake.set(), fa.result()))[1]
        wake.set()
        ok += fa.result()
    return count_wrong(bed, what, guarded, ok), ok


def outage(bed, proxy, what, guarded, n=10):
    """Redis bị ngắt khi một yêu cầu đang giữ khóa, đúng lúc `n` yêu cầu khác tới. Khóa lấy qua `Cache.lock` như API: Redis lỗi thì cho qua.
    Mọi yêu cầu dừng giữa kiểm và ghi cho tới khi tất cả đã kiểm xong."""
    bed.reset()
    one_left(bed)
    c = Cache("redis://127.0.0.1:6392/12")
    held, cut, ready = threading.Event(), threading.Event(), threading.Barrier(n + 1, timeout=20)

    def one(i):
        if i:
            cut.wait()
        with c.lock(bed.NAME[what], 60000) as free:
            assert free                                                    # người đầu giữ khóa thật; người sau được cho qua vì Redis lỗi
            seen = bed.see(what)
            if not i:
                assert not c.errors                                        # nếu không thì đây không phải là đang giữ khóa
                held.set()
                cut.wait()
            return bed.act(what, guarded, seen, None, i, pause=ready.wait)[1]
    with ThreadPoolExecutor(n + 1) as pool:
        fs = [pool.submit(one, i) for i in range(n + 1)]
        held.wait()
        proxy.set("cut")
        cut.set()
        ok = sum(f.result() for f in fs)
    proxy.set("ok")
    return count_wrong(bed, what, guarded, ok), ok


def wiped(bed, floor, before=50):
    """Redis mất dữ liệu (chuyển nút): số fencing token bắt đầu lại từ 1. Đếm số lần chạy bị từ chối oan trước khi có lần được nhận."""
    bed.reset()
    for k in range(before):
        lk = Lock(bed.r, "job:J1", 5000)
        assert fenced_update(bed.db.state, "J1", lk.acquire(), {"watermark": k})
        lk.release()
    bed.r.flushdb()
    for k in range(2 * before):
        lk = Lock(bed.r, "job:J1", 5000)
        f = lk.acquire(bed.db.state.find_one({"_id": "J1"})["last_fence"] if floor else 0)
        done = fenced_update(bed.db.state, "J1", f, {"watermark": 1000 + k})
        lk.release()
        if done:
            return k


def stalls(reps=10):
    bed, out = Bed(), []
    for what in ("job", "model", "eps"):
        for kind in LOCKS[1:]:
            for guarded in (False, True):
                for order in ("B xong trước", "A ghi trước"):
                    for strict in (False, True) if what == "job" and guarded else (True,):
                        got = [stall(bed, what, kind, guarded, order, strict) for _ in range(reps)]
                        out.append({"fault": "treo quá TTL", "what": what, "lock": kind, "write": WRITES[guarded], "order": order, "checks_seen": strict,
                                    "wrong_runs": sum(w > 0 for w, _ in got), "nobody_won": sum(ok == 0 for _, ok in got), "runs": reps})
    return out


def outages(reps=10):
    bed, out = Bed(), []
    proxy = Proxy(6392)
    for what in ("job", "model", "eps"):
        for guarded in (False, True):
            got = [outage(bed, proxy, what, guarded) for _ in range(reps)]
            out.append({"fault": "Redis bị ngắt", "what": what, "write": WRITES[guarded], "wrong_runs": sum(w > 0 for w, _ in got),
                        "wrong_max": max(w for w, _ in got), "nobody_won": sum(ok == 0 for _, ok in got), "runs": reps})
    proxy.set("cut")
    for floor in (False, True):
        out.append({"fault": "Redis mất dữ liệu", "fence_floor": floor, "runs_refused_before_recovery": wiped(bed, floor), "earlier_runs": 50})
    return out


def latency(n=500):
    bed, out = Bed(), []
    bed.reset()

    def calls():
        s = bed.r.info("commandstats")
        return (s.get("cmdstat_eval", {"calls": 0})["calls"], sum(v["calls"] for k, v in s.items() if k != "cmdstat_info"),
                sum(bed.cl.admin.command("serverStatus")["opcounters"][k] for k in ("insert", "query", "update", "delete", "command")))
    for clients in (1, 10):
        for kind in LOCKS[1:]:
            def one(i):
                lk = bed.lock(kind, f"t{threading.get_ident()}")
                t = time.perf_counter()
                got = lk.acquire()
                mid = time.perf_counter()
                lk.release()
                return (mid - t) * 1000, (time.perf_counter() - mid) * 1000, got is not None
            with ThreadPoolExecutor(clients) as pool:
                list(pool.map(one, range(clients * 5)))
                a = calls()
                got = list(pool.map(one, range(n)))
                b = calls()
            out.append({"lock": kind, "clients": clients, "acquire": summary([g[0] for g in got]), "release": summary([g[1] for g in got]),
                        "acquired": sum(g[2] for g in got), "redis_calls": round((b[0] - a[0]) / n, 2),
                        "redis_commands_with_script": round((b[1] - a[1]) / n, 2), "mongo_ops": round((b[2] - a[2]) / n, 2)})
    return out


PARTS = {"burst": burst, "stall": stalls, "outage": outages, "latency": latency}

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    t = time.perf_counter()
    r = redis.Redis.from_url(REDIS)
    if r.dbsize():
        raise SystemExit("Redis DB 12 đang có dữ liệu, không dùng để đo")
    try:
        result = PARTS[sys.argv[1]]()
    finally:
        MongoClient(MONGO).drop_database(DB)
        r.flushdb()
    with open(f"{OUT}/{sys.argv[1]}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    for row in result:
        print(json.dumps(row, ensure_ascii=False))
    print(f"{time.perf_counter() - t:.0f} giây")
