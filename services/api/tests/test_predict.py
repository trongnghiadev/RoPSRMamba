"""POST /predict: quyền, đơn vị, mô hình, và gửi hàng đợi. Database riêng, không cần dump."""
import json
import os
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app.cache import Cache
from services.api.app.main import create_app
from services.api.app.queue import SqsQueue
from services.api.app.storage import S3Storage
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


class Storage:
    def url(self, key, seconds):
        return f"https://s3/{key}?{seconds}"


def api(db, queue=None, storage=None):
    return TestClient(create_app(MONGO_URI, DB, "", queue=queue, storage=storage))


@pytest.fixture()
def predicted(db):
    db.predictions.insert_one({"image_id": "a", "model_version": "m:1", "gradcam_key": None})
    return db


def test_gradcam_request_then_link(predicted):
    db, q = predicted, Queue()
    c, head = api(db, q, Storage()), token(predicted, "tech")
    r = c.post("/images/a/gradcam", headers=head)
    j = db.jobs.find_one()
    assert r.status_code == 202 and r.json() == {"ready": False, "job_id": j["_id"], "model_version": "m:1"}
    assert (j["type"], j["task"], j["image_ids"]) == ("infer", "gradcam", ["a"])
    assert q.sent == [{"job_id": j["_id"], "image_id": "a", "model_version": "m:1", "task": "gradcam"}]
    assert c.get("/images/a/gradcam", headers=head).json()["detail"] == "no_gradcam"
    assert c.post("/images/a/gradcam", headers=head).json()["job_id"] == j["_id"] and len(q.sent) == 1      # đang chạy: dùng lại
    db.jobs.update_one({}, {"$set": {"status": "failed"}})
    assert c.post("/images/a/gradcam", headers=head).json()["job_id"] != j["_id"]                            # lỗi: làm lại được
    db.predictions.update_one({}, {"$set": {"gradcam_key": "outputs/j/a/gradcam.webp", "gradcam": {"target": "rop", "empty": False}}})
    r = c.post("/images/a/gradcam", headers=head)
    assert r.status_code == 200 and r.json()["ready"] and len(q.sent) == 2
    r = c.get("/images/a/gradcam", headers=head).json()
    assert r == {"url": "https://s3/outputs/j/a/gradcam.webp?300", "expires_in": 300, "model_version": "m:1", "target": "rop", "empty": False}


@pytest.mark.parametrize("over", [{"image_ids": ["b"]}, {"model_version": "m:0"}, {"task": None}, {"status": "succeeded"},
                                  {"created_at": datetime(2020, 1, 1, tzinfo=timezone.utc)}])
def test_only_the_same_running_job_is_reused(predicted, over):
    now = datetime.now(timezone.utc)
    predicted.jobs.insert_one({"_id": "cu", "type": "infer", "task": "gradcam", "org_id": "o1", "user_id": "u", "image_ids": ["a"], "model_version": "m:1",
                               "status": "running", "progress": 0.0, "created_at": now, "updated_at": now, **over})
    r = api(predicted, Queue()).post("/images/a/gradcam", headers=token(predicted, "doctor"))
    assert r.status_code == 202 and r.json()["job_id"] != "cu"


@pytest.mark.parametrize("image, who, code, why", [("b", "doctor", 404, "no_prediction"), ("z", "doctor", 404, "not_found"), ("a", "other", 404, "not_found"),
                                                   ("d", "doctor", 404, "not_found"), ("a", "admin", 403, "missing_permission")])
def test_gradcam_refusals(predicted, image, who, code, why):
    predicted.users.insert_one({"_id": "admin", "org_id": "o1", "effective_mask": Int64(0xE009), "perm_version": 1, "status": "active"})
    c, q = api(predicted, Queue(), Storage()), predicted
    r = c.post(f"/images/{image}/gradcam", headers=token(q, who))
    assert (r.status_code, r.json()["detail"]) == (code, why) and q.jobs.count_documents({}) == 0
    assert c.get(f"/images/{image}/gradcam", headers=token(q, who)).status_code == code


def test_gradcam_without_queue_or_storage(predicted, monkeypatch):
    monkeypatch.delenv("QUEUE_URL", raising=False)
    monkeypatch.delenv("BUCKET", raising=False)
    c, head = api(predicted), token(predicted, "doctor")
    assert c.post("/images/a/gradcam", headers=head).json()["detail"] == "queue_unavailable"
    predicted.predictions.update_one({}, {"$set": {"gradcam_key": "k", "gradcam": {}}})
    assert c.get("/images/a/gradcam", headers=head).json()["detail"] == "storage_unavailable"


def test_presigned_url(monkeypatch):
    for k, v in (("AWS_ACCESS_KEY_ID", "test"), ("AWS_SECRET_ACCESS_KEY", "test"), ("AWS_DEFAULT_REGION", "ap-south-1")):
        monkeypatch.setenv(k, v)
    url = S3Storage("lake").url("outputs/j/a/gradcam.webp", 300)
    assert url.startswith("https://lake.s3.") and "/outputs/j/a/gradcam.webp?" in url
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in url and "X-Amz-Expires=300" in url


def test_presigned_upload(monkeypatch):
    """Mọi thứ người tải có thể sửa đều phải nằm trong chữ ký."""
    for k, v in (("AWS_ACCESS_KEY_ID", "test"), ("AWS_SECRET_ACCESS_KEY", "test"), ("AWS_DEFAULT_REGION", "ap-south-1")):
        monkeypatch.setenv(k, v)
    url, headers = S3Storage("lake").put_url("landing/source=upload/o1/a.jpg", 300, 123, "image/jpeg", "00" * 32, {"org-id": "o1", "eye": "OD"})
    q = parse_qs(urlsplit(url).query)
    assert set(q["X-Amz-SignedHeaders"][0].split(";")) == {"host", "content-length", *(k.lower() for k in headers)}
    assert {k.lower() for k in headers} == {"content-type", "x-amz-checksum-sha256", "x-amz-meta-org-id", "x-amz-meta-eye"} and q["X-Amz-Expires"] == ["300"]
    assert headers["x-amz-checksum-sha256"] == "A" * 43 + "="


@needs_redis
def test_live_counters(db, rds):
    db.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                          for u, o, m in (("boss", "o1", 1 << 14), ("boss2", "o2", 1 << 14))])
    api = TestClient(create_app(MONGO_URI, DB, REDIS_URL, queue=Queue()))
    assert api.post("/predict", headers=token(db, "doctor"), json={"image_ids": ["a", "b"]}).status_code == 202
    r = api.get("/orgs/o1/live?minutes=5", headers=token(db, "boss"))
    assert r.status_code == 200 and (r.json()["total"]["queued"], r.json()["waiting"], len(r.json()["minutes"])) == (2, 2, 5)
    assert [api.get(f"/orgs/o1/live{q}", headers=token(db, u)).status_code for u, q in
            (("doctor", ""), ("boss2", ""), ("boss", "?minutes=61"), ("boss", "?minutes=0"))] == [403, 404, 422, 422]


@needs_redis
def test_a_failed_request_is_not_waiting(db, rds):
    db.users.insert_one({"_id": "boss", "org_id": "o1", "effective_mask": Int64(1 << 14), "perm_version": 1, "status": "active"})
    api = TestClient(create_app(MONGO_URI, DB, REDIS_URL, queue=Queue(fail=True)))
    assert api.post("/predict", headers=token(db, "doctor"), json={"image_ids": ["a"]}).status_code == 503
    assert api.get("/orgs/o1/live", headers=token(db, "boss")).json()["total"]["queued"] == 0


@needs_redis
def test_drift_windows(db, rds):
    from services.inference.drift import Monitor
    db.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                          for u, o, m in (("boss", "o1", 1 << 14), ("boss2", "o2", 1 << 14))])
    api = TestClient(create_app(MONGO_URI, DB, REDIS_URL, queue=Queue()))
    assert api.get("/orgs/o1/drift", headers=token(db, "boss")).json() == {"watched": False}
    ref = {"brightness": {"edges": [50.0], "counts": [5, 5]}, "resolution": {"names": ["640x480", "khác"], "counts": [10, 0]}}
    m = Monitor(Cache(REDIS_URL), {"qc_version": "qc-0.1", "window": 2, "consecutive": 1, "orgs": {"o1": {"reference": ref, "thresholds": {"brightness": 9, "resolution": 0.2}}}})
    for i in "ab":
        m.observe("o1", i, {"width": 1, "height": 1, "brightness": 60.0})
    r = api.get("/orgs/o1/drift", headers=token(db, "boss")).json()
    assert r["alert"] == ["resolution"] and r["windows"][0]["counts"] == {"brightness": [0, 2], "resolution": [0, 2]}
    assert [api.get("/orgs/o1/drift", headers=token(db, u)).status_code for u in ("doctor", "boss2")] == [403, 404]
    down = TestClient(create_app(MONGO_URI, DB, "")).get("/orgs/o1/drift", headers=token(db, "boss"))
    assert (down.status_code, down.json()["detail"]) == (503, "live_unavailable")


def test_live_counters_without_redis(db):
    db.users.insert_one({"_id": "boss", "org_id": "o1", "effective_mask": Int64(1 << 14), "perm_version": 1, "status": "active"})
    r = TestClient(create_app(MONGO_URI, DB, "")).get("/orgs/o1/live", headers=token(db, "boss"))
    assert (r.status_code, r.json()["detail"]) == (503, "live_unavailable")


class Sqs:
    """SQS giả: chỉ biết hàng đợi chính và DLQ của nó."""
    def __init__(self, redrive=True, dlq=True):
        self.redrive, self.dlq, self.asked = redrive, dlq, []

    def get_queue_attributes(self, QueueUrl, AttributeNames):
        self.asked.append(QueueUrl)
        if QueueUrl.endswith("/q"):
            a = {"ApproximateNumberOfMessages": "3", "ApproximateNumberOfMessagesNotVisible": "1"}
            a |= {"RedrivePolicy": '{"deadLetterTargetArn":"arn:aws:sqs:ap-south-1:0:q-dlq","maxReceiveCount":3}'} if self.redrive else {}
        elif not self.dlq:
            raise RuntimeError("AccessDenied")
        else:
            a = {"ApproximateNumberOfMessages": "2", "ApproximateNumberOfMessagesNotVisible": "5"}
        return {"Attributes": {k: v for k, v in a.items() if k in AttributeNames}}            # như SQS thật: không hỏi thì không trả


def test_queue_counts_dead_messages():
    def stats(**kw):
        q = SqsQueue.__new__(SqsQueue)
        q.sqs, q.url = Sqs(**kw), "https://sqs/0/q"
        return q.stats(), q.sqs.asked
    assert stats() == ({"kind": "sqs", "waiting": 3, "running": 1, "dead": 7}, ["https://sqs/0/q", "https://sqs/0/q-dlq"])
    # không biết thì để trống, không báo 0; số tin đang chờ vẫn phải có
    for kw in ({"redrive": False}, {"dlq": False}):
        assert stats(**kw)[0] == {"kind": "sqs", "waiting": 3, "running": 1, "dead": None}
