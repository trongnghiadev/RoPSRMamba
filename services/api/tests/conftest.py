"""Test chạy trên bản sao `rop_api_test` của dump (không đụng rop_ops) và Redis DB 15.
Test cần Redis tự bỏ qua khi Redis không truy cập được; các test API khi đó chạy ở chế độ không cache."""
import os

import pytest
import redis
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

os.environ.setdefault("ROP_API_AUTOSTART", "0")
from services.api.app import auth  # noqa: E402
from services.api.app.main import create_app  # noqa: E402

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
REDIS_URL = os.environ.get("REDIS_TEST_URL", "redis://localhost:6379/15")
TEST_DB = "rop_api_test"
COLLS = ["users", "organizations", "roles", "models", "jobs", "images", "predictions", "cases"]


def _probe():
    try:
        return redis.Redis.from_url(REDIS_URL, socket_connect_timeout=0.3).ping()
    except redis.RedisError:
        return False


REDIS_UP = _probe()       # dò một lần: khi container Redis tắt, tra DNS tên "redis" mất vài giây


def redis_up():
    return REDIS_UP


needs_redis = pytest.mark.skipif(not REDIS_UP, reason="Redis không truy cập được")


@pytest.fixture(scope="session")
def mongo():
    cl = MongoClient(MONGO_URI)
    cl.drop_database(TEST_DB)
    for c in COLLS:
        cl.rop_ops[c].aggregate([{"$out": {"db": TEST_DB, "coll": c}}])
    db = cl[TEST_DB]
    # người chỉ có vai trò org_admin: có CASE_READ nhưng không có RESULT_VIEW
    db.users.insert_one({"_id": "usr_test_admin_only", "org_id": "org_rop_vl", "email": "admin.only@demo.invalid",
                         "roles": ["org_admin"], "grant_mask": Int64(0), "deny_mask": Int64(0), "effective_mask": Int64(0xE009),
                         "perm_version": 1, "status": "active"})
    yield db
    cl.drop_database(TEST_DB)


@pytest.fixture()
def rds():
    if not redis_up():
        yield None
        return
    r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    r.flushdb()
    yield r
    r.flushdb()


@pytest.fixture()
def client(mongo, rds):
    app = create_app(MONGO_URI, TEST_DB, REDIS_URL if rds is not None else "")
    return TestClient(app)


def token(db, uid):
    return {"Authorization": "Bearer " + auth.mint(uid, db.users.find_one({"_id": uid})["perm_version"])}
