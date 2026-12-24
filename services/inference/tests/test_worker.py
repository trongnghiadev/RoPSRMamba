"""Xử lý tin hàng đợi: giao trùng, giao muộn, lỗi dữ liệu, lỗi hệ thống. MongoDB thật với validator của seed, suy luận giả."""
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from services.inference import handler, worker
from services.inference.models import DirStore, Models
from services.inference.tests.fixtures import add_image, add_model, fundus, pooled_onnx

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
DB = "rop_worker_test"
SEED = os.path.join(os.path.dirname(__file__), "..", "..", "..", "seed")
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
MV, SHA = "densenet121.ra_in1k:v1", "a" * 64


class NoCache:
    def __init__(self):
        self.deleted = []

    def delete(self, *keys):
        self.deleted += keys

    def script(self, lua, keys, args):
        return None                                               # như khi không có Redis


@pytest.fixture(scope="module")
def base():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    try:
        cl.admin.command("ping")
    except PyMongoError:
        pytest.skip("không có MongoDB")
    cl.drop_database(DB)
    with open(os.path.join(SEED, "validators.json"), encoding="utf-8") as f:
        v = json.load(f)
    for c in ("jobs", "predictions", "models"):
        cl[DB].create_collection(c, validator={"$jsonSchema": v[c]}, validationLevel="strict")
    cl[DB].predictions.create_index([("image_id", 1), ("model_version", 1)], unique=True)
    yield cl[DB]
    cl.drop_database(DB)


@pytest.fixture
def db(base):
    for c in ("jobs", "predictions", "models", "images"):
        base[c].delete_many({})
    base.images.insert_many([{"_id": i, "org_id": "o", "case_id": "c", "status": {"x": "excluded", "d": "deleted"}.get(i, "ingested"),
                              "qc": {"flags": {"a": ["has_exif_device_xml"], "b": ["too_dark", "no_patient_id"]}.get(i, [])}, "s3": {"bronze": f"s3://lake/objects/bronze/{i}.png"}} for i in "abxd"])
    base.models.insert_many([
        {"_id": MV, "model_name": "densenet121.ra_in1k", "onnx_file": "model.onnx", "onnx_sha256": SHA, "data_version": "dv", "metrics": {},
         "status": "active", "uploaded_by": "u", "activated_by": "v", "simulated": False},
        {"_id": "sim:2", "model_name": "sim", "onnx_file": "model.onnx", "onnx_sha256": SHA, "data_version": "dv", "metrics": {}, "status": "retired",
         "uploaded_by": "u", "activated_by": "v", "simulated": True},
        {"_id": "ens:1", "model_name": "ens", "onnx_sha256": SHA, "data_version": "dv", "metrics": {}, "status": "retired", "uploaded_by": "u",
         "activated_by": "v", "simulated": False},
        {"_id": "sim:1", "model_name": "sim", "onnx_sha256": SHA, "data_version": "dv", "metrics": {}, "status": "retired", "uploaded_by": "u",
         "activated_by": "v", "simulated": True}])
    return base


def job(db, ids, mv=MV, **kw):
    db.jobs.insert_one({"_id": "j", "type": "infer", "org_id": "o", "user_id": "u", "image_ids": list(ids), "model_version": mv, "status": "queued",
                        "progress": 0.0, "results": [], "error": None, "created_at": NOW, "updated_at": NOW, "finished_at": None, **kw})


def msg(i, n=1, mv=MV):
    return {"messageId": f"{i}{n}", "body": json.dumps({"job_id": "j", "image_id": i, "model_version": mv}), "attributes": {"ApproximateReceiveCount": str(n)}}


class Infer:
    def __init__(self, prob=0.8, **over):
        self.calls, self.prob, self.over = [], prob, over

    def __call__(self, e):
        self.calls.append(e)
        return {"flags": [], "preprocess_version": "pv", "silver_sha256": "s", "models": [{"prob": self.prob}], **self.over}


def run(db, infer, *msgs):
    c = NoCache()
    return [f["itemIdentifier"] for f in worker.handle({"Records": list(msgs)}, db, c, infer)["batchItemFailures"]], c.deleted


def state(db):
    j = db.jobs.find_one({"_id": "j"})
    return j["status"], j["progress"], j["error"]


def test_job_runs_to_the_end(db):
    job(db, "ab")
    inf = Infer()
    assert run(db, inf, msg("a")) == ([], ["job:j:v1", f"pred:o:a:{MV}"])
    assert state(db) == ("running", 0.5, None) and db.jobs.find_one()["finished_at"] is None
    run(db, inf, msg("b"))
    assert state(db) == ("succeeded", 1, None) and db.jobs.find_one()["finished_at"] is not None
    assert inf.calls[0] == {"image_key": "objects/bronze/a.png", "models": [{"id": MV, "onnx_sha256": SHA}]}
    a, b = (db.predictions.find_one({"image_id": i}) for i in "ab")
    assert a["probs"] == {"densenet121": 0.8, "ensemble": 0.8} and (a["pred"], a["confidence"]) == ("rop", 0.8)
    assert (a["data_version"], a["onnx_sha256"], a["preprocess_version"], a["silver_sha256"], a["org_id"], a["job_id"]) == ("dv", SHA, "pv", "s", "o", "j")
    assert (a["low_confidence"], b["low_confidence"], b["flags"]) == (False, True, ["too_dark"])
    assert a["flags"] == [] and (a["case_id"], a["calibrated"], a["threshold"]) == ("c", False, 0.5)


def test_flags_from_preprocessing(db):
    job(db, "a")
    run(db, Infer(flags=["fov_not_found"]), msg("a"))
    assert db.predictions.find_one()["low_confidence"] is True


@pytest.mark.parametrize("p, pred", [(0.5, "rop"), (0.4999, "no_rop"), (0.6, "rop")])
def test_threshold(db, p, pred):
    job(db, "a")
    run(db, Infer(p), msg("a"))
    assert db.predictions.find_one()["pred"] == pred


def test_times_are_taken_after_inference(db):
    job(db, "a")
    done = []

    def slow(e):
        time.sleep(0.2)
        done.append(datetime.now(timezone.utc).replace(microsecond=0))
        return Infer()(e)
    run(db, slow, msg("a"))
    for t in (db.predictions.find_one()["updated_at"], db.jobs.find_one()["finished_at"]):
        assert t.replace(tzinfo=timezone.utc) >= done[0]


@pytest.mark.parametrize("n, infer", [(1, Infer()), (3, None)])
def test_cache_is_cleared_after_the_write(db, n, infer):
    """Xóa trước khi ghi thì API có thể cache lại trạng thái cũ."""
    job(db, "a")
    seen = []

    class Cache:
        def delete(self, key, *_):
            seen.append((key, len(db.jobs.find_one()["results"])))
    worker.handle({"Records": [msg("a", n)]}, db, Cache(), infer or boom)
    assert seen == [("job:j:v1", 1)]


@pytest.mark.parametrize("body", [{"job_id": {"$ne": None}, "image_id": "a", "model_version": MV}, {"job_id": "j"}, []])
def test_forged_message(db, body):
    job(db, "a")
    r = {"messageId": "m", "body": json.dumps(body), "attributes": {"ApproximateReceiveCount": "3"}}
    assert run(db, Infer(), r)[0] == ["m"] and state(db) == ("queued", 0, None)


def test_negative_confidence(db):
    job(db, "a")
    run(db, Infer(0.1), msg("a"))
    p = db.predictions.find_one()
    assert (p["pred"], p["confidence"]) == ("no_rop", 0.9)


def test_redelivery_changes_nothing(db):
    job(db, "ab")
    inf = Infer()
    run(db, inf, msg("a"), msg("a"), msg("b"))
    before = list(db.predictions.find()), db.jobs.find_one()
    run(db, inf, msg("a", 2), msg("b", 2))
    assert len(inf.calls) == 2 and (list(db.predictions.find()), db.jobs.find_one()) == before
    assert state(db) == ("succeeded", 1, None) and len(db.jobs.find_one()["results"]) == 2


def test_parallel_messages(db):
    ids = [f"p{k}" for k in range(16)]
    db.images.insert_many([{"_id": i, "org_id": "o", "status": "ingested", "s3": {"bronze": f"s3://lake/{i}"}} for i in ids])
    job(db, ids)
    ts = [threading.Thread(target=run, args=(db, Infer(), msg(i))) for i in ids for _ in range(2)]
    [t.start() for t in ts], [t.join() for t in ts]
    fails = [i for i in ids if db.predictions.count_documents({"image_id": i}) != 1]
    assert fails == [] and state(db)[:2] == ("succeeded", 1) and len(db.jobs.find_one()["results"]) == 16


@pytest.mark.parametrize("image, mv, over, why", [
    ("a", MV, {"error": "decode_failed", "models": []}, "decode_failed"), ("x", MV, {}, "image_not_available"),
    ("khong_co", MV, {}, "image_not_available"), ("d", MV, {}, "image_not_available"), ("a", "sim:1", {}, "model_not_servable"),
    ("a", "sim:2", {}, "model_not_servable"), ("a", "ens:1", {}, "model_not_servable"), ("a", "mat:1", {}, "model_not_servable")])
def test_data_errors_are_final(db, image, mv, over, why):
    job(db, [image], mv)
    assert run(db, Infer(**over), msg(image, mv=mv))[0] == []
    assert state(db) == ("failed", 1, "1 ảnh lỗi")
    assert db.jobs.find_one()["results"] == [{"image_id": image, "error": why}] and db.predictions.count_documents({}) == 0


def boom(_):
    raise ConnectionError("S3")


def test_system_error_goes_back_to_the_queue(db):
    job(db, "ab")
    assert run(db, boom, msg("a"))[0] == ["a1"] and run(db, boom, msg("a", 2))[0] == ["a2"]
    assert state(db) == ("queued", 0, None)
    assert run(db, boom, msg("a", 3))[0] == ["a3"]                       # lần cuối: vẫn trả lại để vào DLQ
    assert db.jobs.find_one()["results"] == [{"image_id": "a", "error": "internal_error"}]
    run(db, Infer(), msg("b"))
    assert state(db) == ("failed", 1, "1 ảnh lỗi")
    run(db, Infer(), msg("a"))                                            # chạy lại từ DLQ
    assert state(db) == ("succeeded", 1, None)


def test_one_bad_message_does_not_stop_the_batch(db):
    job(db, "a")
    assert run(db, Infer(), {"messageId": "hong", "body": "khong phai json"}, msg("a"))[0] == ["hong"]
    assert state(db)[0] == "succeeded"


def test_late_error_does_not_overwrite_success(db):
    job(db, "a")
    run(db, Infer(), msg("a"))
    assert worker.mark(db, "j", "a", "internal_error") is False
    assert state(db) == ("succeeded", 1, None)


@pytest.mark.parametrize("kw", [{"status": "cancelled"}, {"status": "failed", "error": "enqueue_failed"}])
def test_stopped_job_is_left_alone(db, kw):
    job(db, "a", **kw)
    inf = Infer()
    assert run(db, inf, msg("a"))[0] == [] and inf.calls == []
    assert worker.mark(db, "j", "a", None) is False and state(db)[0] == kw["status"]


def test_message_not_belonging_to_the_job(db):
    job(db, "a")
    inf = Infer()
    run(db, inf, msg("b"), msg("a", mv="sim:1"))
    assert inf.calls == [] and state(db)[0] == "queued"


def test_retrained_file_replaces_prediction(db):
    job(db, "a")
    run(db, Infer(0.8), msg("a"))
    db.models.update_one({"_id": MV}, {"$set": {"onnx_sha256": "b" * 64}})
    run(db, Infer(0.2), msg("a"))
    p = db.predictions.find_one()
    assert db.predictions.count_documents({}) == 1 and p["onnx_sha256"] == "b" * 64 and p["pred"] == "no_rop"


def test_lambda_routes_queue_events(db, monkeypatch):
    job(db, "a")
    monkeypatch.setattr(worker, "connect", lambda: db)
    monkeypatch.setattr(worker, "connect_cache", NoCache)
    monkeypatch.setattr(handler, "runtime", lambda: None)
    monkeypatch.setattr(handler, "infer", lambda e, m: Infer()(e))
    monkeypatch.setattr(handler, "_db", None)
    assert handler.lambda_handler({"Records": [msg("a")]}, None) == {"batchItemFailures": []}
    assert state(db)[0] == "succeeded"


class Explain:
    def __init__(self, **over):
        self.calls, self.files, self.over = [], {}, over

    def __call__(self, e):
        self.calls.append(e)
        return {"prob": 0.8, "silver_sha256": "s", "layer": "A", "peak": 2.5, "share": 0.7, "webp": b"anh", **self.over}

    def write(self, key, data, kind):
        self.files[key] = data, kind


def cam(db, ex, n=1, cache=None):
    m = msg("a", n)
    m["body"] = json.dumps({**json.loads(m["body"]), "job_id": "g", "task": "gradcam"})
    return worker.handle({"Records": [m]}, db, cache or NoCache(), None, ex, ex.write)["batchItemFailures"]


@pytest.fixture
def predicted(db):
    job(db, "a")
    run(db, Infer(), msg("a"))
    db.jobs.insert_one({**db.jobs.find_one(), "_id": "g", "task": "gradcam", "status": "queued", "results": [], "finished_at": None})
    return db


def test_gradcam_is_stored_once(predicted):
    db, ex, c = predicted, Explain(), NoCache()
    before = db.predictions.find_one()
    assert cam(db, ex, cache=c) == [] and db.jobs.find_one({"_id": "g"})["status"] == "succeeded"
    p, path = db.predictions.find_one(), "outputs/g/a/gradcam.webp"
    assert ex.files == {path: (b"anh", "image/webp")} and c.deleted == ["job:g:v1", f"pred:o:a:{MV}"]
    assert p["gradcam_key"] == path and p["gradcam"] == {"target": "rop", "layer": "A", "peak": 2.5, "share": 0.7, "empty": False}
    assert ex.calls == [{"image_key": "objects/bronze/a.png", "model": {"id": MV, "onnx_sha256": SHA}}] and p["updated_at"] > before["updated_at"]
    same = set(before) - {"gradcam_key", "gradcam", "updated_at"}
    assert {k: p[k] for k in same} == {k: before[k] for k in same}
    j = db.jobs.find_one({"_id": "g"})
    cam(db, ex, 2)
    assert len(ex.calls) == 1 and db.predictions.find_one() == p and db.jobs.find_one({"_id": "g"}) == j


@pytest.mark.parametrize("over, why", [({"prob": 0.79}, "prediction_mismatch"), ({"silver_sha256": "khac"}, "prediction_mismatch"),
                                       ({"error": "decode_failed"}, "decode_failed")])
def test_gradcam_must_match_the_prediction(predicted, over, why):
    ex = Explain(**over)
    assert cam(predicted, ex) == [] and ex.files == {} and predicted.predictions.find_one()["gradcam_key"] is None
    assert predicted.jobs.find_one({"_id": "g"})["results"][0]["error"] == why


@pytest.mark.parametrize("change", [lambda db: db.predictions.delete_many({}), lambda db: db.models.update_one({"_id": MV}, {"$set": {"onnx_sha256": "b" * 64}})])
def test_gradcam_needs_a_current_prediction(predicted, change):
    change(predicted)
    ex = Explain()
    cam(predicted, ex)
    assert ex.calls == [] and predicted.jobs.find_one({"_id": "g"})["results"][0]["error"] == "no_prediction"


def test_prediction_replaced_while_explaining(predicted):
    """Bản đồ của tệp mô hình cũ không được gắn vào dự đoán mới, và job phải báo lỗi."""
    class Replace(Explain):
        def __call__(self, e):
            predicted.predictions.update_one({}, {"$set": {"onnx_sha256": "b" * 64}})
            return super().__call__(e)
    cam(predicted, Replace())
    assert predicted.predictions.find_one()["gradcam_key"] is None
    assert predicted.jobs.find_one({"_id": "g"})["results"][0]["error"] == "prediction_mismatch"


def test_new_prediction_drops_the_old_map(predicted):
    cam(predicted, Explain())
    predicted.models.update_one({"_id": MV}, {"$set": {"onnx_sha256": "b" * 64}})
    predicted.jobs.update_one({"_id": "j"}, {"$set": {"status": "queued", "results": []}})
    run(predicted, Infer(), msg("a"))
    p = predicted.predictions.find_one()
    assert p["onnx_sha256"] == "b" * 64 and p["gradcam_key"] is None and p["gradcam"] is None


def test_empty_map_is_recorded(predicted):
    cam(predicted, Explain(peak=0.0, share=0.0))
    assert predicted.predictions.find_one()["gradcam"]["empty"] is True


def test_gradcam_write_failure_is_retried(predicted):
    class Broken(Explain):
        def write(self, *_):
            raise ConnectionError("S3")
    assert cam(predicted, Broken()) == [{"itemIdentifier": "a1"}] and predicted.predictions.find_one()["gradcam_key"] is None


def test_task_must_match_the_job(predicted):
    ex, inf = Explain(), Infer()
    m = msg("a")
    m["body"] = json.dumps({**json.loads(m["body"]), "task": "gradcam"})          # job "j" là job suy luận
    worker.handle({"Records": [m]}, predicted, NoCache(), inf, ex, ex.write)
    m["body"] = json.dumps({**json.loads(m["body"]), "task": "xoa"})
    assert worker.handle({"Records": [m]}, predicted, NoCache(), inf, ex, ex.write)["batchItemFailures"] and ex.calls == inf.calls == []


def test_lambda_runs_gradcam_for_real(db, monkeypatch, tmp_path):
    """Qua lambda_handler với mô hình nhỏ và ảnh thật trên đĩa: suy luận, rồi Grad-CAM, tới tệp WebP."""
    lake = str(tmp_path)
    m, key = add_model(lake, *MV.split(":"), make=pooled_onnx), add_image(lake, fundus())
    db.models.update_one({"_id": MV}, {"$set": {"onnx_sha256": m["onnx_sha256"]}})
    db.images.update_one({"_id": "a"}, {"$set": {"s3.bronze": f"s3://lake/{key}"}})
    job(db, "a")
    db.jobs.insert_one({**db.jobs.find_one(), "_id": "g", "task": "gradcam"})
    monkeypatch.setattr(worker, "connect", lambda: db)
    monkeypatch.setattr(worker, "connect_cache", NoCache)
    monkeypatch.setattr(handler, "_db", None)
    monkeypatch.setattr(handler, "_models", Models(DirStore(lake), handler.PREPROCESS_VERSION, cache_dir=str(tmp_path / "c")))
    g = msg("a", 2)
    g["body"] = json.dumps({"job_id": "g", "image_id": "a", "model_version": MV, "task": "gradcam"})
    assert handler.lambda_handler({"Records": [msg("a"), g]}, None) == {"batchItemFailures": []}
    p = db.predictions.find_one()
    assert p["gradcam_key"] == "outputs/g/a/gradcam.webp" and (tmp_path / p["gradcam_key"]).read_bytes()[8:12] == b"WEBP"


def ago(minutes):
    t = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return {"created_at": t, "updated_at": t}


def test_sweep_closes_a_stuck_job(db):
    job(db, "ab", **ago(61))
    c = NoCache()
    assert worker.sweep(db, c) == {"timed_out": 2} and state(db) == ("failed", 1, "2 ảnh lỗi")
    assert db.jobs.find_one()["finished_at"] is not None and "job:j:v1" in c.deleted and db.predictions.count_documents({}) == 0
    assert worker.sweep(db, c) == {}
    run(db, Infer(), msg("a"), msg("b"))                                  # tin đến muộn
    assert state(db) == ("succeeded", 1, None)


def test_sweep_keeps_finished_images(db):
    """`a` đã ghi kết quả, `b` lỗi trước đó, `d` không còn dùng được: chỉ ảnh thiếu được đóng, mỗi ảnh đúng lý do."""
    job(db, "abd", **ago(61), status="running", results=[{"image_id": "a", "error": None}, {"image_id": "b", "error": "internal_error"}])
    assert worker.sweep(db, NoCache()) == {"image_not_available": 1}
    assert {r["image_id"]: r["error"] for r in db.jobs.find_one()["results"]} == {"a": None, "b": "internal_error", "d": "image_not_available"}


def test_sweep_uses_an_existing_prediction(db):
    """Hàm bị giết sau khi ghi dự đoán, trước khi ghi job."""
    job(db, "a")
    run(db, Infer(), msg("a"))
    p = db.predictions.find_one()
    db.jobs.update_one({}, {"$set": {"status": "queued", "results": [], **ago(61)}})
    assert worker.sweep(db, NoCache()) == {"ok": 1} and state(db) == ("succeeded", 1, None) and db.predictions.find_one() == p


def test_sweep_gradcam_job(predicted):
    predicted.jobs.update_one({"_id": "g"}, {"$set": ago(61)})
    assert worker.sweep(predicted, NoCache()) == {"timed_out": 1}
    assert predicted.jobs.find_one({"_id": "g"})["status"] == "failed" and state(predicted)[0] == "succeeded"
    assert predicted.predictions.find_one()["gradcam_key"] is None


@pytest.mark.parametrize("kw", [ago(50), {**ago(600), "status": "succeeded"}, {**ago(600), "status": "failed"}, {**ago(600), "status": "cancelled"},
                                {**ago(600), "simulated": True}, {**ago(600), "type": "export"}])
def test_sweep_leaves_other_jobs_alone(db, kw):
    job(db, "a", **kw)
    before = db.jobs.find_one()
    assert worker.sweep(db, NoCache()) == {} and db.jobs.find_one() == before


def test_sweep_continues_after_an_error(db):
    job(db, "ab", **ago(61))

    class Flaky(NoCache):
        def delete(self, *keys):
            super().delete(*keys)
            if len(self.deleted) == 2:
                raise ConnectionError("Redis")
    assert worker.sweep(db, Flaky()) == {"error": 1, "timed_out": 1} and state(db)[0] == "failed"


def test_lambda_routes_sweep(db, monkeypatch):
    job(db, "a", **ago(61))
    monkeypatch.setattr(worker, "connect", lambda: db)
    monkeypatch.setattr(worker, "connect_cache", NoCache)
    monkeypatch.setattr(handler, "_db", None)
    assert handler.lambda_handler({"task": "sweep"}, None) == {"timed_out": 1}


def test_sweep_keeps_an_error_written_meanwhile(db):
    job(db, "ab", **ago(61))

    class Worker(NoCache):
        def delete(self, *keys):
            if not self.deleted:
                worker.mark(db, "j", "b", "decode_failed")
            super().delete(*keys)
    worker.sweep(db, Worker())
    assert {r["image_id"]: r["error"] for r in db.jobs.find_one()["results"]} == {"a": "timed_out", "b": "decode_failed"}


def test_sweep_broken_job_does_not_block_others(db):
    """Job cũ nhất làm hàm ném lỗi vẫn được đóng, lượt sau tới job tiếp theo."""
    db.images.update_one({"_id": "a"}, {"$unset": {"s3": 1}})
    job(db, "b", **ago(61))
    db.jobs.insert_one({**db.jobs.find_one(), "_id": "hong", "image_ids": ["a"], **ago(90)})
    assert worker.sweep(db, NoCache(), limit=1) == {"error": 1}
    assert db.jobs.find_one({"_id": "hong"})["status"] == "failed" and state(db)[0] == "queued"
    assert worker.sweep(db, NoCache(), limit=1) == {"timed_out": 1} and state(db)[0] == "failed"
