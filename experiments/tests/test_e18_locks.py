"""E18: cách đo phải phát hiện được lỗi. Kiểm rồi ghi phải sai khi người giữ khóa treo, ghi có điều kiện thì không."""
import time

import pytest
import redis
from pymongo import MongoClient

from experiments import e18_locks as e18


def up():
    try:
        redis.Redis.from_url(e18.REDIS, socket_connect_timeout=0.3).ping()
        return MongoClient(e18.MONGO, serverSelectionTimeoutMS=500).admin.command("hello")
    except Exception:
        return None


HELLO = up()
pytestmark = pytest.mark.skipif(not HELLO, reason="cần MongoDB và Redis")


@pytest.fixture()
def bed(monkeypatch):
    monkeypatch.setattr(e18, "DB", "rop_e18_test")
    monkeypatch.setattr(e18, "REDIS", e18.REDIS.rsplit("/", 1)[0] + "/15")
    b = e18.Bed()
    b.reset()
    yield b
    b.cl.drop_database("rop_e18_test")
    b.r.flushdb()


@pytest.mark.parametrize("order", ["B xong trước", "A ghi trước"])
@pytest.mark.parametrize("what", ["job", "eps", "model"])
def test_stalled_holder(bed, what, order):
    if what == "model" and "setName" not in HELLO:
        pytest.skip("kích hoạt mô hình cần replica set")
    assert e18.stall(bed, what, e18.LOCKS[2], False, order, True)[0] == 1
    assert e18.stall(bed, what, e18.LOCKS[2], True, order, True) == (0, 1)


def test_fence_alone_lets_both_in_when_the_old_holder_writes_first(bed):
    assert e18.stall(bed, "job", e18.LOCKS[2], True, "A ghi trước", False)[0] == 1


def test_lease(bed):
    a, b = (e18.Lease(bed.db.locks, "x", 100) for _ in "ab")
    assert a.acquire() == 1 and b.acquire() is None
    time.sleep(0.12)
    assert b.acquire() == 2 and a.release() is False
    assert b.release() and a.acquire() == 3


def test_redis_that_lost_its_data(bed):
    assert e18.wiped(bed, False, before=5) == 5 and e18.wiped(bed, True, before=5) == 0
