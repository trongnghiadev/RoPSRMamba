"""Khóa phân tán (§6.14.1): loại trừ, fencing tăng dần, nhả đúng chủ, và lần ghi của tiến trình
đã mất khóa (khóa hết hạn giữa chừng) bị MongoDB từ chối nhờ last_fence."""
import threading
import time

import pytest
import redis

from services.api.app.cache import Cache
from services.api.app.locks import Lock, fenced_update
from services.api.tests.conftest import REDIS_URL, needs_redis

@pytest.fixture()
def runs(mongo):
    mongo.pipeline_runs.delete_many({})
    mongo.pipeline_runs.insert_one({"_id": "J1", "status": "idle"})
    yield mongo.pipeline_runs
    mongo.pipeline_runs.drop()


@needs_redis
def test_exclusive_and_fence_increases(rds):
    a, b = Lock(rds, "job:J1", 5000), Lock(rds, "job:J1", 5000)
    f1 = a.acquire()
    assert f1 is not None and b.acquire() is None
    assert a.release()
    f2 = b.acquire()
    assert f2 is not None and f2 > f1


@needs_redis
def test_release_only_by_owner(rds):
    a = Lock(rds, "model:activate", 150)
    a.acquire()
    time.sleep(0.25)                       # khóa của a hết hạn
    b = Lock(rds, "model:activate", 5000)
    assert b.acquire() is not None
    assert a.release() is False and a.extend() is False
    assert rds.get("lock:model:activate") == b.token        # a không xóa nhầm khóa của b


@needs_redis
def test_stale_holder_write_rejected(rds, runs):
    a = Lock(rds, "job:J1", 200)
    fa = a.acquire()
    time.sleep(0.35)                       # a "treo" lâu hơn TTL (GC dài, Lambda chậm)
    assert a.extend() is False             # heartbeat thất bại: job đúng ra phải tự dừng
    b = Lock(rds, "job:J1", 5000)
    fb = b.acquire()
    assert fb > fa
    assert fenced_update(runs, "J1", fb, {"status": "succeeded", "by": "b"}) is True
    assert fenced_update(runs, "J1", fa, {"status": "succeeded", "by": "a"}) is False   # a không biết mình mất khóa, vẫn ghi
    doc = runs.find_one({"_id": "J1"})
    assert doc["by"] == "b" and doc["last_fence"] == fb


@needs_redis
def test_single_flight_one_fill(rds):
    c, calls, out = Cache(REDIS_URL), [], []

    def fill():
        calls.append(1)
        time.sleep(0.3)                    # giả lập truy vấn Athena chậm
        return {"n": 42}
    ts = [threading.Thread(target=lambda: out.append(c.get_or_fill("dash:q1:dv1", 60, fill))) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(calls) == 1
    assert all(v == {"n": 42} for v, _ in out)
    assert sorted({how for _, how in out}) == ["fill", "waited"]


def test_redis_down_lock_raises_and_cache_falls_back():
    dead = redis.Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    with pytest.raises(redis.RedisError):
        Lock(dead, "job:J1", 1000).acquire()
    v, how = Cache("redis://127.0.0.1:1/0").get_or_fill("k", 60, lambda: {"ok": 1})
    assert (v, how) == ({"ok": 1}, "no_cache")


def test_circuit_breaker_skips_dead_redis():
    c = Cache("redis://127.0.0.1:1/0", down_for_s=60)
    c.get_json("a")
    t = time.monotonic()
    for _ in range(100):
        c.get_json("a")
    assert c.errors == 1 and time.monotonic() - t < 0.1     # chỉ thử Redis một lần, sau đó bỏ qua
