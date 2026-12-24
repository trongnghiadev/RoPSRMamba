"""Bộ đếm trực tiếp: đếm đúng một lần mỗi kết quả, không bao giờ chặn dự đoán. Cần Redis và MongoDB."""
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
import redis

from services.api.app.cache import Cache
from services.inference import live, worker
from services.inference.tests.test_worker import Infer, base, db, job, msg  # noqa: F401

T = 1_800_000_000 // 60 * 60


@pytest.fixture
def cache():
    c = Cache(os.environ.get("REDIS_TEST_URL", "redis://localhost:6379/15"), timeout=2)
    try:
        c.r.ping()
    except redis.RedisError:
        pytest.skip("không có Redis")
    c.delete(*(live.key(o, m) for o in "op" for m in (T // 60, T // 60 + 1)), *c.r.scan_iter("live:*"))
    yield c
    c.delete("live:none", *c.r.scan_iter("live:*"))


def at(s):
    return datetime.fromtimestamp(s, timezone.utc).replace(tzinfo=None)        # như pymongo trả về


def test_counts_by_minute_and_org(cache):
    live.add(cache, "o", {"queued": 4}, T)
    live.done(cache, "o", None, "rop", ["drift"], at(T - 2), 0.5, T + 1)
    live.done(cache, "o", None, "no_rop", ["too_dark"], at(T), 0.5, T + 61)
    live.done(cache, "o", "decode_failed", now=T + 62)
    live.done(cache, "p", None, "rop", [], at(T), 0.5, T, watched=True)
    d = live.read(cache, "o", 2, T + 70)
    assert [m["minute"] for m in d["minutes"]] == [T, T + 60]
    assert d["total"] == {"queued": 4, "done": 2, "failed": 1, "rop": 1, "low_confidence": 2, "drift": 1}
    assert (d["waiting"], d["drift_now"]) == (1, False)
    assert d["latency_s"] == {"p50": 3, "p95": 90, "over_max": 0}
    assert d["cost_usd_estimate"] == pytest.approx(3008 / 1024 * live.USD_PER_GB_S, abs=1e-6)
    d = live.read(cache, "o", 1, T + 70)                         # số đang chờ tính trên cả giờ, không theo `minutes`
    assert d["total"]["done"] == 1 and d["waiting"] == 1
    assert 0 < cache.r.ttl(live.key("o", T // 60)) <= live.TTL


def test_empty_and_unavailable(cache):  # noqa: F811
    d = live.read(cache, "none", 3, T)
    assert len(d["minutes"]) == 3 and d["waiting"] == 0 and d["latency_s"]["p50"] is None and d["drift_now"] is False
    dead = Cache("redis://localhost:1/0")
    assert live.read(dead, "o", 3) is None
    live.add(dead, "o", {"queued": 1})


def test_slow_results_have_no_upper_bound(cache):
    live.done(cache, "o", None, "rop", [], at(T - 5000), 0, T)
    assert live.read(cache, "o", 1, T)["latency_s"] == {"p50": None, "p95": None, "over_max": 1}


def test_worker_counts_each_result_once(db, cache):  # noqa: F811
    job(db, "ab")
    db.jobs.update_one({"_id": "j"}, {"$set": {"created_at": datetime.now(timezone.utc) - timedelta(seconds=10)}})
    for m in (msg("a"), msg("a"), msg("b")):
        worker.handle({"Records": [m]}, db, cache, Infer())
    t = live.read(cache, "o", 5)
    assert (t["total"]["done"], t["total"]["rop"], t["latency_s"]["p50"]) == (2, 2, 13)


def test_failures_are_counted(db, cache):  # noqa: F811
    job(db, "ax")

    def broken(e):
        raise ConnectionError("S3")
    worker.handle({"Records": [msg("x")]}, db, cache, Infer())
    worker.handle({"Records": [msg("a", 1)]}, db, cache, broken)
    assert live.read(cache, "o", 5)["total"]["failed"] == 1      # còn thử lại thì chưa tính là lỗi
    worker.handle({"Records": [msg("a", 3)]}, db, cache, broken)
    assert live.read(cache, "o", 5)["total"]["failed"] == 2


def test_counting_never_blocks_a_prediction(db, cache, monkeypatch):  # noqa: F811
    job(db, "a")
    monkeypatch.setattr(live, "ADD", "return khong_co()")
    r = worker.handle({"Records": [msg("a")]}, db, cache, Infer())
    assert r == {"batchItemFailures": []} and db.predictions.count_documents({}) == 1


def test_gradcam_is_not_counted(db, cache):  # noqa: F811
    job(db, "a", task="gradcam")
    m = {**msg("a"), "body": json.dumps({**json.loads(msg("a")["body"]), "task": "gradcam"})}
    worker.handle({"Records": [m]}, db, cache, Infer(), lambda e: None, None)
    assert db.jobs.find_one()["status"] == "failed" and live.read(cache, "o", 5)["total"]["failed"] == 0


def test_a_repeated_failure_is_counted_once(db, cache):  # noqa: F811
    job(db, "ax")

    def broken(e):
        raise ConnectionError("S3")
    for _ in range(3):
        worker.handle({"Records": [msg("x")]}, db, cache, Infer())
        worker.handle({"Records": [msg("a", 3)]}, db, cache, broken)
    assert live.read(cache, "o", 5)["total"]["failed"] == 2
    worker.handle({"Records": [msg("a")]}, db, cache, Infer())       # chạy lại từ DLQ
    assert live.read(cache, "o", 5)["total"]["done"] == 1


def test_bad_input_is_swallowed(cache):
    live.done(cache, "o", None, "rop", None, "khong phai ngay", 0.1)
    live.done(cache, "o", None, "rop", [], "khong phai ngay", 0.1)
