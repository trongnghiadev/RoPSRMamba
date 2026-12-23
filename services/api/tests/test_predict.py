"""POST /predict: quyền, đơn vị, mô hình, và gửi hàng đợi. Database riêng, không cần dump."""
import json
import os
from datetime import datetime, timezone

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app.main import create_app
from services.api.app.queue import SqsQueue
from services.api.tests.conftest import MONGO_URI, REDIS_URL, needs_redis, token

DB = "rop_predict_test"
SEED = os.path.join(os.path.dirname(__file__), "..", "..", "..", "seed")
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


class Queue:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send(self, messages):
        if self.fail:
            raise ConnectionError("SQS")
        self.sent += messages


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    with open(os.path.join(SEED, "validators.json"), encoding="utf-8") as f:
        d.create_collection("jobs", validator={"$jsonSchema": json.load(f)["jobs"]}, validationLevel="strict")
    d.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                         for u, o, m in (("doctor", "o1", 0x1FF7), ("tech", "o1", 0xB7), ("other", "o2", 0x1FF7))])
    d.images.insert_many([{"_id": i, "org_id": o, "status": s} for i, o, s in
                          (("a", "o1", "ingested"), ("b", "o1", "ingested"), ("x", "o1", "excluded"), ("d", "o1", "deleted"), ("z", "o2", "ingested"))])
    d.models.insert_one({"_id": "m:1", "status": "active", "simulated": False, "onnx_file": "model.onnx"})
    yield d
    cl.drop_database(DB)


def call(db, ids, who="doctor", queue=None):
    q = queue or Queue()
    return TestClient(create_app(MONGO_URI, DB, "", queue=q)).post("/predict", headers=token(db, who), json={"image_ids": ids}), q


def test_job_and_messages(db):
    r, q = call(db, ["a", "b", "a"])
    assert r.status_code == 202 and r.json()["images"] == 2 and r.json()["model_version"] == "m:1"
    j = db.jobs.find_one()
    assert (j["_id"], j["status"], j["image_ids"], j["user_id"], j["org_id"]) == (r.json()["job_id"], "queued", ["a", "b"], "doctor", "o1")
    assert q.sent == [{"job_id": j["_id"], "image_id": i, "model_version": "m:1"} for i in "ab"]


@pytest.mark.parametrize("ids, who, code, why", [
    (["a", "z"], "doctor", 404, "not_found"), (["khong_co"], "doctor", 404, "not_found"), (["d"], "doctor", 404, "not_found"), (["a", "x"], "doctor", 409, "image_excluded"),
    (["a"], "tech", 403, "missing_permission"), (["a"], "other", 404, "not_found")])
def test_refusals_leave_no_job(db, ids, who, code, why):
    r, q = call(db, ids, who)
    assert (r.status_code, r.json()["detail"]) == (code, why) and q.sent == [] and db.jobs.count_documents({}) == 0


@pytest.mark.parametrize("ids", [[], [str(k) for k in range(21)]])
def test_limits(db, ids):
    assert call(db, ids)[0].status_code == 422


@pytest.mark.parametrize("change, why", [({"$set": {"status": "retired"}}, "no_active_model"), ({"$set": {"simulated": True}}, "model_not_servable"),
                                         ({"$unset": {"onnx_file": 1}}, "model_not_servable")])
def test_needs_a_real_active_model(db, change, why):
    db.models.update_one({}, change)
    r, _ = call(db, ["a"])
    assert (r.status_code, r.json()["detail"]) == (503, why) and db.jobs.count_documents({}) == 0


def test_queue_failure_is_visible(db):
    r, _ = call(db, ["a"], queue=Queue(fail=True))
    j = db.jobs.find_one()
    assert r.status_code == 503 and (j["status"], j["error"]) == ("failed", "enqueue_failed") and j["finished_at"] is not None


def test_partial_failure_stops_the_job(db):
    class Partial(Queue):
        def send(self, messages):
            db.jobs.update_one({}, {"$set": {"status": "running", "progress": 0.5}})
            raise RuntimeError
    assert call(db, ["a", "b"], queue=Partial())[0].status_code == 503
    assert db.jobs.find_one()["error"] == "enqueue_failed"


def test_error_after_everything_was_done(db):
    class Late(Queue):
        def send(self, messages):
            db.jobs.update_one({}, {"$set": {"status": "succeeded", "progress": 1.0}})
            raise TimeoutError
    assert call(db, ["a"], queue=Late())[0].status_code == 202 and db.jobs.find_one()["status"] == "succeeded"


@needs_redis
def test_model_is_not_read_from_cache(db, rds):
    rds.set("model:active", '"m:old"')
    r = TestClient(create_app(MONGO_URI, DB, REDIS_URL, queue=Queue())).post("/predict", headers=token(db, "doctor"), json={"image_ids": ["a"]})
    assert r.json()["model_version"] == "m:1"


def test_without_queue(db, monkeypatch):
    monkeypatch.delenv("QUEUE_URL", raising=False)
    r = TestClient(create_app(MONGO_URI, DB, "")).post("/predict", headers=token(db, "doctor"), json={"image_ids": ["a"]})
    assert r.status_code == 503 and db.jobs.count_documents({}) == 0


def test_sqs_batches_and_reports_failure():
    class Sqs:
        def __init__(self):
            self.sizes = []

        def send_message_batch(self, QueueUrl, Entries):
            self.sizes.append(len(Entries))
            assert QueueUrl == "u" and len({e["Id"] for e in Entries}) == len(Entries)
            return {"Failed": [{}]} if len(self.sizes) == 3 else {}
    q = SqsQueue.__new__(SqsQueue)
    q.sqs, q.url = Sqs(), "u"
    q.send([{"k": k} for k in range(12)])
    assert q.sqs.sizes == [10, 2]
    with pytest.raises(RuntimeError):
        q.send([{}])
