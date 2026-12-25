"""E12: cache Redis trước MongoDB (đề tài §6.14, §7.1). API thật chạy bằng uvicorn, gọi qua HTTP, trên bản sao `rop_e12` và Redis DB 11.

    python -m experiments.e12_cache latency    # có cache, trượt cache, không cache; khoảng 1 phút
    python -m experiments.e12_cache session    # mười người dùng cùng lúc trong 30 giây, có và không có cache
    python -m experiments.e12_cache revoke     # thu hồi quyền có hiệu lực sau bao lâu, có đối chứng không xóa cache
    python -m experiments.e12_cache down       # Redis bị ngắt hoặc treo giữa chừng

Kết quả ghi vào `work/e12/<phần>.json`. Cả hai database nháp được xóa khi xong.
"""
import json
import os
import random
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx
import redis
from pymongo import MongoClient, monitoring

os.environ.setdefault("ROP_API_AUTOSTART", "0")
os.environ.setdefault("API_TOKEN_SECRET", secrets.token_hex(16))

MONGO = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017/?directConnection=true")
REDIS_HOST, REDIS_PORT, REDIS_DB = "127.0.0.1", 6379, 11
DB, OUT = "rop_e12", "work/e12"
COLLS = ("users", "organizations", "roles", "models", "jobs", "images", "predictions", "cases")
ORG, DOCTOR, ADMIN, TECH = "org_rop_vl", "usr_bs_rop_vl", "usr_qt_rop_vl", "usr_ktv_rop_vl"


# ---------- máy chủ được đo: API như khi chạy thật, thêm một route đọc số đếm

class Count(monitoring.CommandListener):
    n, lock = 0, threading.Lock()

    def started(self, event):
        with Count.lock:
            Count.n += 1

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


def serve(port, redis_url):
    import uvicorn

    from services.api.app.cache import Cache
    from services.api.app.main import create_app
    monitoring.register(Count())
    seen, lock, read, fill = Counter(), threading.Lock(), Cache.get_json, Cache.get_or_fill

    def tally(kind, hit):
        with lock:
            seen[f"{kind}:{'hit' if hit else 'miss'}"] += 1

    def get_json(self, key):
        v = read(self, key)
        if not key.startswith("dash:"):                                    # `get_or_fill` đọc cùng một key nhiều lần cho một yêu cầu
            tally(key.split(":")[0], v is not None)
        return v

    def get_or_fill(self, key, *a, **k):
        v, how = fill(self, key, *a, **k)
        tally(key.split(":")[0], how in ("hit", "waited"))
        return v, how
    Cache.get_json, Cache.get_or_fill = get_json, get_or_fill
    if os.environ.get("E12_KEEP_STALE"):                                   # đối chứng: đổi quyền mà không xóa cache
        Cache.delete = lambda self, *keys: None
    app = create_app(MONGO, DB, redis_url, rate_limit=10**9)

    @app.get("/counts")
    def counts():
        return {"run": os.environ.get("E12_RUN"), "mongo": Count.n, "cache": dict(seen)}
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="error")


class Server:
    def __init__(self, port, redis_url, **env):
        self.url, me = f"http://127.0.0.1:{port}", secrets.token_hex(8)
        self.p = subprocess.Popen([sys.executable, "-m", "experiments.e12_cache", "serve", str(port), redis_url], env={**os.environ, **env, "E12_RUN": me})
        try:
            for _ in range(100):
                try:
                    if self.counts()["run"] != me:
                        raise RuntimeError(f"cổng {port} đang do một máy chủ khác giữ")
                    return
                except httpx.HTTPError:
                    time.sleep(0.2)
            raise RuntimeError("API không khởi động được")
        except BaseException:
            self.__exit__()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.p.terminate()
        self.p.wait()

    def counts(self):
        return httpx.get(self.url + "/counts", timeout=5).json()


# ---------- chuẩn bị

def redis_url(port=REDIS_PORT):
    return f"redis://{REDIS_HOST}:{port}/{REDIS_DB}"


class Scratch:
    """Bản sao dữ liệu và một Redis DB trống; xóa cả hai khi xong."""

    def __enter__(self):
        self.r = redis.Redis(REDIS_HOST, REDIS_PORT, REDIS_DB, decode_responses=True)
        if self.r.dbsize():
            raise SystemExit(f"Redis DB {REDIS_DB} đang có dữ liệu, không dùng để đo")
        self.cl = MongoClient(MONGO)
        try:
            self.copy()
        except BaseException:
            self.__exit__()
            raise
        return self

    def copy(self):
        self.cl.drop_database(DB)
        src, self.db = self.cl.rop_ops, self.cl[DB]
        for c in COLLS:
            src[c].aggregate([{"$out": {"db": DB, "coll": c}}])
            for i in src[c].list_indexes():
                if i["name"] != "_id_" and "expireAfterSeconds" not in i:
                    self.db[c].create_index(list(i["key"].items()))

    def __exit__(self, *_):
        self.cl.drop_database(DB)
        self.r.flushdb()

    def token(self, uid):
        from services.api.app import auth
        return {"Authorization": "Bearer " + auth.mint(uid, self.db.users.find_one({"_id": uid})["perm_version"], 3600)}

    def paths(self, n=40):
        """Đường dẫn thật của từng route, đều trả 200 với quản trị đơn vị (dashboard cần quyền xem thống kê, bác sĩ không có)."""
        model = self.db.models.find_one({"status": "active"})["_id"]
        images = [p["image_id"] for p in self.db.predictions.aggregate([
            {"$match": {"model_version": model}}, {"$lookup": {"from": "images", "localField": "image_id", "foreignField": "_id", "as": "i"}},
            {"$match": {"i.org_id": ORG}}, {"$sort": {"image_id": 1}}, {"$limit": n}, {"$project": {"image_id": 1}}])]
        jobs = [j["_id"] for j in self.db.jobs.find({"org_id": ORG, "status": "succeeded"}, {"_id": 1}).sort("_id", 1).limit(n)]
        assert len(images) == len(jobs) == n
        return {"trạng thái job": [f"/jobs/{j}" for j in jobs], "dự đoán của ảnh": [f"/images/{i}/prediction" for i in images],
                "danh sách ca": [f"/orgs/{ORG}/cases"], "dashboard": [f"/orgs/{ORG}/dashboard"]}


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def summary(ms):
    return {"n": len(ms), "p50_ms": round(statistics.median(ms), 2), "p95_ms": round(pct(ms, 0.95), 2)}


def get(c, path, head):
    t = time.perf_counter()
    r = c.get(path, headers=head)
    return (time.perf_counter() - t) * 1000, r.status_code


# ---------- các phần đo

def latency(s, rounds=5, n=40, clients=10):
    """"trượt cache" chỉ trượt key dữ liệu, quyền và mô hình đang dùng vẫn trúng. Ba cấu hình xen kẽ nhau trong từng vòng, để nhiễu của máy chia đều."""
    head, paths, ms, ops, cmds = s.token(ADMIN), s.paths(), {}, {}, {}

    def commands():
        return sum(v["calls"] for k, v in s.r.info("commandstats").items() if k not in ("cmdstat_info", "cmdstat_ping"))

    def run(srv, name, route, miss, many):
        todo = [paths[route][i % len(paths[route])] for i in range(n * (3 if many else 1))]
        with httpx.Client(base_url=srv.url, limits=httpx.Limits(max_keepalive_connections=clients)) as c:
            for p in dict.fromkeys(todo):                                  # làm nóng cache và kết nối
                assert get(c, p, head)[1] == 200, p
            before, sent = srv.counts()["mongo"], commands()
            if many:
                with ThreadPoolExecutor(clients) as pool:
                    got = list(pool.map(lambda p: get(c, p, head), todo))
            else:
                got = []
                for p in todo:
                    if miss:
                        for k in s.r.keys("*"):
                            if not k.startswith(("perm:", "rl:", "model:", "fence:")):
                                s.r.delete(k)
                    got.append(get(c, p, head))
            assert all(code == 200 for _, code in got)
            key = (route, name, clients if many else 1)
            ms.setdefault(key, []).extend(t for t, _ in got)
            ops.setdefault(key, []).append((srv.counts()["mongo"] - before) / len(got))
            if not miss:                                                   # khi ép trượt thì chính phép đo cũng gửi lệnh
                cmds.setdefault(key, []).append((commands() - sent) / len(got))

    with Server(8111, redis_url()) as on, Server(8112, "") as off:
        for k in range(rounds):
            order = [(on, "có cache", False), (on, "trượt cache", True), (off, "không cache", False)]
            for srv, name, miss in order[k % 3:] + order[:k % 3]:
                for route in paths:
                    run(srv, name, route, miss, False)
                    if not miss:
                        run(srv, name, route, miss, True)
    return [{"route": r, "config": c, "clients": k, **summary(v), "mongo_per_request": round(statistics.mean(ops[r, c, k]), 2),
             "redis_per_request": round(statistics.mean(cmds[r, c, k]), 2) if (r, c, k) in cmds else None} for (r, c, k), v in sorted(ms.items())]


def session(s, users=10, secs=30):
    """Mỗi người: hỏi trạng thái một job đang chạy mỗi 2 giây, mở một ảnh mỗi giây (ảnh đầu danh sách được mở nhiều hơn), mở danh sách ca
    mỗi 10 giây; người có quyền thì mở cả dashboard. Mười phiên chia cho ba tài khoản của một đơn vị. Tỉ lệ trúng phụ thuộc vào cách dùng giả định này."""
    paths, heads, out = s.paths(), [s.token(u) for u in (DOCTOR, ADMIN, TECH)], []
    busy = [j.split("/")[-1] for j in paths["trạng thái job"][:3]]
    s.db.jobs.update_many({"_id": {"$in": busy}}, {"$set": {"status": "running"}})

    def person(url, who):
        rng, plan = random.Random(who), []
        off = rng.random()
        plan += [(off + t, f"/jobs/{busy[who % 3]}") for t in range(0, secs, 2)]
        plan += [(off + t + 0.3, paths["dự đoán của ảnh"][min(int(rng.paretovariate(0.8)) - 1, 39)]) for t in range(secs)]
        plan += [(off * 10 + t, paths[r][0]) for r in ("danh sách ca", "dashboard")[:2 if who % 3 == 1 else 1] for t in range(0, secs - 10, 10)]
        ms, t0 = [], time.perf_counter()
        with httpx.Client(base_url=url) as c:
            for at, p in sorted(plan):
                time.sleep(max(0, at - (time.perf_counter() - t0)))
                t, code = get(c, p, heads[who % 3])
                assert code == 200, p
                ms.append(t)
        return ms

    for name, url in (("có cache", redis_url()), ("không cache", "")):
        with Server(8111, url) as srv, ThreadPoolExecutor(users) as pool:
            before = srv.counts()
            ms = [t for part in pool.map(lambda w: person(srv.url, w), range(users)) for t in part]
            after = srv.counts()
            seen = {k: after["cache"].get(k, 0) - before["cache"].get(k, 0) for k in after["cache"]}
            kinds = {k.split(":")[0] for k in seen}
            out.append({"config": name, **summary(ms), "mongo_commands": after["mongo"] - before["mongo"],
                        "hit_rate": {k: round(seen.get(f"{k}:hit", 0) / (seen.get(f"{k}:hit", 0) + seen.get(f"{k}:miss", 0)), 3) for k in sorted(kinds)} if url else None})
    return out


def revoke(s, trials=40, readers=4):
    """Bốn luồng hỏi `/me` liên tục trong lúc quản trị đơn vị đổi quyền của người đó, một luồng khác xóa `perm:` liên tục để các luồng đọc
    nạp lại cache đúng lúc quyền đang đổi. Token cũ phải bị từ chối với mọi câu hỏi gửi sau khi lệnh đổi quyền trả lời."""
    from services.api.app import auth
    out = []
    for name, url, env in (("có cache", redis_url(), {}), ("không cache", "", {}), ("đối chứng: có cache, không xóa key", redis_url(), {"E12_KEEP_STALE": "1"})):
        change, tail, late, after = [], [], 0, 0
        with Server(8111, url, **env) as srv, httpx.Client(base_url=srv.url) as boss:
            for _ in range(trials):
                s.r.delete(f"perm:{DOCTOR}")
                u = s.db.users.find_one({"_id": DOCTOR})
                head, stop, seen = {"Authorization": "Bearer " + auth.mint(DOCTOR, u["perm_version"], 3600)}, threading.Event(), []

                def read():
                    with httpx.Client(base_url=srv.url) as c:
                        while not stop.is_set():
                            t = time.perf_counter()
                            seen.append((t, c.get("/me", headers=head).status_code))

                def evict():
                    while not stop.wait(0.003):
                        s.r.delete(f"perm:{DOCTOR}")
                ts = [threading.Thread(target=read) for _ in range(readers)] + [threading.Thread(target=evict)] * (not env)
                [t.start() for t in ts]
                time.sleep(0.1 + random.random() * 0.02)
                sent = time.perf_counter()
                r = boss.patch(f"/admin/users/{DOCTOR}", headers=s.token(ADMIN), json={"perm_version": u["perm_version"], "deny": [] if u["deny_mask"] else ["CASE_READ"]})
                done = time.perf_counter()
                assert r.status_code == 200, r.text
                assert s.db.users.find_one({"_id": DOCTOR})["perm_version"] > u["perm_version"]      # không đổi gì thì token cũ vẫn đúng
                time.sleep(0.05)
                stop.set()
                [t.join() for t in ts]
                assert all(code == 200 for t, code in seen if t < sent - 0.05)
                after += sum(t >= done for t, _ in seen)
                late += sum(code == 200 for t, code in seen if t >= done)
                change.append((done - sent) * 1000)
                tail.append((max(t for t, code in seen if code == 200) - sent) * 1000)
        out.append({"config": name, "trials": trials, "asked_after_done": after, "let_in_after_done": late, "change_took_ms": summary(change),
                    "last_accepted_sent_after_ms": summary(tail)})
    return out


class Proxy:
    """Đứng giữa API và Redis để ngắt (`cut`: từ chối kết nối) hoặc treo (`hang`: nhận mà không trả lời)."""

    def __init__(self, port):
        self.port, self.mode, self.open = port, "ok", []
        self.listen()

    def listen(self):
        self.s = socket.create_server(("127.0.0.1", self.port))
        threading.Thread(target=self.accept, args=(self.s,), daemon=True).start()

    def accept(self, s):
        while True:
            try:
                a, _ = s.accept()
                b = socket.create_connection((REDIS_HOST, REDIS_PORT))
            except OSError:
                return
            self.open += [a, b]
            for x, y in ((a, b), (b, a)):
                threading.Thread(target=self.pump, args=(x, y), daemon=True).start()

    def pump(self, x, y):
        try:
            while data := x.recv(65536):
                while self.mode == "hang":
                    time.sleep(0.01)
                y.sendall(data)
        except OSError:
            pass
        for z in (x, y):
            z.close()

    def set(self, mode):
        self.mode = mode
        if mode == "cut":
            self.s.close()
            for z in self.open:
                try:
                    z.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            self.open = []
        elif mode == "ok" and self.s.fileno() == -1:
            self.listen()


def down(s, before=3, broken=8, after=9):
    paths, out = s.paths(), []
    for mode in ("cut", "hang"):
        s.r.flushdb()
        proxy = Proxy(6391)
        with Server(8111, redis_url(6391)) as srv, httpx.Client(base_url=srv.url, timeout=30) as c:
            head, rows, todo = s.token(ADMIN), [], [p for r in paths.values() for p in r[:1]]
            for p in todo:
                get(c, p, head)
            t0, state = time.perf_counter(), "trước"
            while (now := time.perf_counter() - t0) < before + broken + after:
                want = "trước" if now < before else "lỗi" if now < before + broken else "sau"
                if want != state:
                    proxy.set(mode if want == "lỗi" else "ok")
                    state = want
                p = todo[len(rows) % len(todo)]
                hits = srv.counts()["cache"] if state == "sau" else None
                t = time.perf_counter() - t0
                ms, code = get(c, p, head)
                hit = hits is not None and srv.counts()["cache"].get("perm:hit", 0) > hits.get("perm:hit", 0)
                rows.append((state, t, ms, code, hit))
                time.sleep(0.005)
        proxy.set("cut")
        part = {k: [r for r in rows if r[0] == k] for k in ("trước", "lỗi", "sau")}
        back = [r[1] - before - broken for r in part["sau"] if r[4]]
        out.append({"mode": mode, "requests": len(rows), "not_200": sum(r[3] != 200 for r in rows),
                    **{k: {**summary([r[2] for r in v]), "max_ms": round(max(r[2] for r in v), 1), "over_100_ms": sum(r[2] > 100 for r in v)} for k, v in part.items()},
                    "cache_back_after_s": round(min(back), 1) if back else None})
    return out


PARTS = {"latency": latency, "session": session, "revoke": revoke, "down": down}

if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "")
    else:
        os.makedirs(OUT, exist_ok=True)
        t = time.perf_counter()
        with Scratch() as s:
            result = PARTS[sys.argv[1]](s)
        with open(f"{OUT}/{sys.argv[1]}.json", "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        for row in result:
            print(json.dumps(row, ensure_ascii=False))
        print(f"{time.perf_counter() - t:.0f} giây")
