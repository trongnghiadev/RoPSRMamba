"""Kích hoạt mô hình: hai người, không bao giờ có hai mô hình active, lỗi giữa chừng không để lại trạng thái dở.
Dùng database riêng, không cần dump; cần MongoDB replica set (transaction)."""
import json
import os
import re
import threading
from datetime import datetime, timezone

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.client_session import ClientSession
from pymongo.errors import DuplicateKeyError

from services.api.app import registry
from services.api.app.locks import Lock
from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, REDIS_URL, needs_redis, token

DB = "rop_registry_test"
SEED = os.path.join(os.path.dirname(__file__), "..", "..", "..", "seed")
SYS = 0x3F0000                      # sys_admin: có MODEL_MANAGE và MODEL_ACTIVATE
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def base():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    if "setName" not in cl.admin.command("hello"):
        pytest.skip("MongoDB không phải replica set")
    cl.drop_database(DB)
    d = cl[DB]
    with open(os.path.join(SEED, "validators.json"), encoding="utf-8") as f:
        v = json.load(f)
    for c in ("models", "audit_logs"):
        d.create_collection(c, validator={"$jsonSchema": v[c]}, validationLevel="strict")
    # index đúng như bản khởi tạo thật
    with open(os.path.join(SEED, "mongo-init.js"), encoding="utf-8") as f:
        assert re.search(r'models\.createIndex\(\{ status: 1 \}, \{ name: "one_active", unique: true, '
                         r'partialFilterExpression: \{ status: "active" \} \}\)', f.read())
    d.models.create_index("status", name="one_active", unique=True, partialFilterExpression={"status": "active"})
    yield d
    cl.drop_database(DB)


def model(i, status="candidate", by="up", **kw):
    return {"_id": i, "onnx_sha256": "a" * 64, "data_version": "dv-1", "metrics": {}, "status": status, "uploaded_by": by,
            "activated_by": None, "created_at": NOW, **kw}


@pytest.fixture()
def db(base):
    for c in ("models", "audit_logs", "users"):
        base[c].delete_many({})
    base.users.insert_many([{"_id": u, "org_id": None, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                            for u, m in (("up", SYS), ("boss", SYS), ("boss2", SYS), ("manage_only", 1 << 16), ("doctor", 0x1FF7))])
    base.models.insert_many([model("m:old", "active", activated_by="boss"), model("m:new"), model("m:other", by="boss2")])
    return base


@pytest.fixture()
def client(db, rds):
    return TestClient(create_app(MONGO_URI, DB, REDIS_URL if rds is not None else ""))


def act(client, db, who, mid="m:new", v=0):
    return client.post(f"/admin/models/{mid}/activate", headers=token(db, who), json={"registry_version": v})


def state(db):
    return {m["_id"]: m["status"] for m in db.models.find()}


START = {"m:old": "active", "m:new": "candidate", "m:other": "candidate"}


def test_second_person_activates_and_it_is_audited(client, db):
    seen = client.get("/admin/models", headers=token(db, "boss")).json()
    assert set(seen["names"]) <= {m.get(k) for m in seen["models"] for k in ("uploaded_by", "activated_by")}
    assert (seen["active"], seen["registry_version"], len(seen["models"])) == ("m:old", 0, 3)
    r = act(client, db, "boss", v=seen["registry_version"])
    assert r.status_code == 200 and r.json() == {"active": "m:new", "registry_version": 1}
    assert state(db) == {"m:old": "retired", "m:new": "active", "m:other": "candidate"}
    m = db.models.find_one({"_id": "m:new"})
    assert (m["uploaded_by"], m["activated_by"]) == ("up", "boss")
    a = db.audit_logs.find_one()
    assert (a["action"], a["actor_id"], a["target"], a["before"]["active"], a["after"]["active"]) == ("model.activate", "boss", "m:new", "m:old", "m:new")


@pytest.mark.parametrize("who, mid, v, code, why", [
    ("up", "m:new", 0, 403, "same_person"), ("manage_only", "m:new", 0, 403, "missing_permission"), ("doctor", "m:new", 0, 403, "missing_permission"),
    ("boss", "m:khong_co", 0, 404, "not_found"), ("boss", "m:old", 0, 409, "already_active"), ("boss", "m:new", 7, 409, "registry_changed")])
def test_refusals_change_nothing(client, db, who, mid, v, code, why):
    r = act(client, db, who, mid, v)
    assert (r.status_code, r.json()["detail"]) == (code, why)
    assert state(db) == START and db.audit_logs.count_documents({}) == 0


def test_unknown_uploader_is_refused(client, db):
    db.models.update_one({"_id": "m:new"}, {"$set": {"uploaded_by": None}})
    assert act(client, db, "boss").json()["detail"] == "uploader_unknown"


def test_reading_models_needs_manage(client, db):
    assert client.get("/admin/models", headers=token(db, "doctor")).status_code == 403


def test_rollback_follows_the_same_rule(client, db):
    assert act(client, db, "boss").status_code == 200
    assert act(client, db, "up", "m:old", 1).json()["detail"] == "same_person"
    assert act(client, db, "boss", "m:old", 1).json()["registry_version"] == 2
    assert state(db) == {"m:old": "active", "m:new": "retired", "m:other": "candidate"}


def test_first_activation_when_nothing_is_active(client, db):
    db.models.delete_one({"_id": "m:old"})
    assert act(client, db, "boss").status_code == 200
    assert state(db) == {"m:new": "active", "m:other": "candidate"}


def test_failure_midway_rolls_back(db):
    db.command("collMod", "audit_logs", validator={"$jsonSchema": {"required": ["khong_co"]}})      # ghi audit sẽ lỗi
    try:
        with pytest.raises(Exception, match="validation"):
            registry.activate(db, "m:new", "boss", 0, NOW)
    finally:
        with open(os.path.join(SEED, "validators.json"), encoding="utf-8") as f:
            db.command("collMod", "audit_logs", validator={"$jsonSchema": json.load(f)["audit_logs"]})
    assert state(db) == START


def test_nothing_is_kept_when_the_commit_fails(db, monkeypatch):
    def broken(self):
        raise RuntimeError("mất kết nối")
    monkeypatch.setattr(ClientSession, "commit_transaction", broken)
    with pytest.raises(RuntimeError):
        registry.activate(db, "m:new", "boss", 0, NOW)
    assert state(db) == START and db.audit_logs.count_documents({}) == 0


def test_index_violation_becomes_a_conflict(db, monkeypatch):
    monkeypatch.setattr(registry, "current", lambda db, s=None: (None, 0))          # như thể chưa thấy mô hình đang active
    with pytest.raises(registry.Refused, match="registry_changed"):
        registry.activate(db, "m:new", "boss", 0, NOW)
    assert state(db) == START and db.audit_logs.count_documents({}) == 0


def test_concurrent_activations_have_one_winner(db):
    """Không qua khóa Redis: chỉ MongoDB phải đủ để giữ một mô hình active."""
    for _ in range(5):
        db.models.update_many({}, {"$set": {"status": "candidate"}, "$unset": {"registry_version": ""}})
        db.models.update_one({"_id": "m:old"}, {"$set": {"status": "active"}})
        db.audit_logs.delete_many({})
        go, out = threading.Barrier(6), []

        def run(mid):
            go.wait()
            try:
                out.append(registry.activate(db, mid, "boss", 0, NOW))
            except registry.Refused as e:
                out.append(e.reason)
        ts = [threading.Thread(target=run, args=(m,)) for m in ("m:new", "m:other") * 3]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert out.count(1) == 1 and set(out) == {1, "registry_changed"}
        assert list(state(db).values()).count("active") == 1 and db.audit_logs.count_documents({}) == 1


def test_concurrent_first_activation_has_one_winner(db):
    """Chưa có mô hình active thì không có document chung để tranh nhau: index unique phải chặn."""
    db.models.delete_one({"_id": "m:old"})
    go, out = threading.Barrier(2), []

    def run(mid):
        go.wait()
        try:
            out.append(registry.activate(db, mid, "boss", 0, NOW))
        except registry.Refused as e:
            out.append(e.reason)
    ts = [threading.Thread(target=run, args=(m,)) for m in ("m:new", "m:other")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(map(str, out)) == ["1", "registry_changed"] and list(state(db).values()).count("active") == 1


def test_index_blocks_a_second_active(db):
    with pytest.raises(DuplicateKeyError):
        db.models.update_one({"_id": "m:new"}, {"$set": {"status": "active"}})


@needs_redis
def test_lock_and_cache(client, db, rds):
    rds.set("model:active", json.dumps("m:old"))
    held = Lock(rds, "model:activate", 5000)
    held.acquire()
    assert act(client, db, "boss").json()["detail"] == "activation_in_progress" and state(db) == START
    held.release()
    assert act(client, db, "boss").status_code == 200
    assert not rds.exists("model:active") and not rds.exists("lock:model:activate")
    assert act(client, db, "up", "m:old", 1).status_code == 403 and not rds.exists("lock:model:activate")     # từ chối cũng nhả khóa


def test_works_without_redis(db):
    c = TestClient(create_app(MONGO_URI, DB, "redis://127.0.0.1:1/0"))
    assert act(c, db, "boss").status_code == 200


def test_no_active_model_is_503(client, db):
    db.models.delete_one({"_id": "m:old"})
    db.images.insert_one({"_id": "i", "org_id": None})
    r = client.get("/images/i/prediction", headers=token(db, "doctor"))
    db.images.drop()
    assert (r.status_code, r.json()["detail"]) == (503, "no_active_model")
