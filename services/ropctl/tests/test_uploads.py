"""Tải ảnh từ trang web qua API trên máy: đường dẫn ghi có chữ ký → ingest thật → dự đoán lần đầu. Cần MongoDB. Ảnh và mã đều tự đặt."""
import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import cv2
import numpy as np
import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app import auth, uploads
from services.api.app.main import create_app
from services.inference import handler
from services.ingest import imaging
from services.ropctl import local_api

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
DB = "rop_uploads_test"
ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "..")
MODEL = "m.x:1"
KIND = {"jpg": "image/jpeg", "png": "image/png", "tif": "image/tiff"}


def picture(seed, ext="jpg"):
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(img, (320, 240), 200, (40, 90 + seed, 160), -1)
    return cv2.imencode(f".{ext}", img)[1].tobytes()


@pytest.fixture
def world(tmp_path, monkeypatch):
    try:
        cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        cl.drop_database(DB)
    except Exception:
        pytest.skip("không có MongoDB")
    db = cl[DB]
    with open(os.path.join(ROOT, "seed", "validators.json"), encoding="utf-8") as f:
        v = json.load(f)
    for c in ("images", "jobs"):
        db.create_collection(c, validator={"$jsonSchema": v[c]}, validationLevel="strict")
    masks = {"tech": ("o1", 0xB7), "tech2": ("o1", 0xB7), "doc": ("o1", 0x1FF7), "far": ("o2", 0xB7), "boss": ("o1", 0xE009), "blind": ("o1", 0x10)}
    db.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"} for u, (o, m) in masks.items()])
    db.cases.insert_many([{"_id": "case_a", "org_id": "o1", "case_code": "CA-A"}, {"_id": "case_z", "org_id": "o2", "case_code": "CA-Z"}])
    db.models.insert_one({"_id": MODEL, "model_name": "m.x", "status": "active", "simulated": False, "onnx_file": "model.onnx", "onnx_sha256": "a" * 64, "data_version": "dv"})
    for k in ("RAW_DIR", "LAKE_DIR", "OUT_DIR"):
        monkeypatch.setenv(k, str(tmp_path / k))
    monkeypatch.setattr(handler, "infer", lambda e, m: {"flags": [], "preprocess_version": "pv", "silver_sha256": "s", "qc": None, "models": [{"id": MODEL, "prob": 0.9}]})
    app = local_api.build(MONGO_URI, DB, "")
    yield db, TestClient(app), app
    app.state.arrivals.close()
    app.state.queue.close()
    cl.drop_database(DB)
    cl.close()


def head(who="tech"):
    return {"Authorization": f"Bearer {auth.mint(who, 1)}"}


def ask(c, files, who="tech", **body):
    want = [{"sha256": hashlib.sha256(d).hexdigest(), "bytes": len(d), "content_type": KIND[e], "eye": eye} for d, e, eye in files]
    return c.post("/uploads", headers=head(who), json={"files": want, **body})


def put(c, up, data, **headers):
    return c.put(up["url"], content=data, headers={**up["headers"], **headers})


def send(world, data, ext="jpg", eye=None, who="tech", **body):
    _, c, app = world
    up = ask(c, [(data, ext, eye)], who, **body).json()["uploads"][0]
    assert put(c, up, data).status_code == 200 and app.state.arrivals.wait_idle(20)
    return up


def mine(c, who="tech"):
    return c.get("/uploads", headers=head(who)).json()


def test_from_browser_to_prediction(world):
    db, c, app = world
    data = picture(0)
    up = send(world, data, eye="OD", case_id="case_a")
    i = hashlib.sha256(data).hexdigest()
    d = db.images.find_one({"_id": i})
    assert (d["org_id"], d["case_id"], d["eye"], d["source"], d["license"], d["status"]) == ("o1", "case_a", "OD", "upload", "upload", "ingested")
    x, = mine(c)
    assert {k: x[k] for k in ("upload_id", "image_id", "state", "reason", "eye", "case_code", "existed", "prediction")} == {
        "upload_id": up["upload_id"], "image_id": i, "state": "ready", "reason": None, "eye": "OD", "case_code": "CA-A", "existed": False, "prediction": "none"}
    assert c.get(x["thumb"]).headers["content-type"] == "image/webp"
    assert c.get(c.get(f"/images/{i}", headers=head()).json()["preview"]).status_code == 200
    assert c.post("/predict", headers=head(), json={"image_ids": [i]}).status_code == 403                  # kỹ thuật viên không được chạy lại
    ask_first = lambda who="tech": c.post("/uploads/predict", headers=head(who), json={"upload_ids": [up["upload_id"]]})      # noqa: E731
    assert ask_first("tech2").json() == {"images": 0} and ask_first().json() == {"images": 1} and app.state.queue.wait_idle(20)
    assert mine(c)[0]["prediction"] == "done" and db.predictions.count_documents({"image_id": i, "case_id": "case_a"}) == 1
    assert ask_first().json() == {"images": 0} and db.jobs.count_documents({}) == 1                       # đã có dự đoán: không chạy nữa
    assert "rop" not in json.dumps(mine(c)[0]["prediction"])


def test_the_page_never_sees_other_people(world):
    db, c, _ = world
    send(world, picture(1))
    assert mine(c, "tech2") == [] and mine(c, "far") == []
    assert [c.get("/uploads", headers=head(w)).status_code for w in ("boss", "blind")] == [403, 200]
    assert ask(c, [(b"x", "jpg", None)], "boss").status_code == 403
    send(world, picture(2), who="blind")
    assert mine(c, "blind")[0]["thumb"] is None                                                           # không có IMAGE_VIEW


def test_only_cases_of_the_same_unit(world):
    _, c, _ = world
    assert [ask(c, [(b"x", "jpg", None)], w, case_id=k).status_code for w, k in (("tech", "case_z"), ("tech", "none"), ("blind", "case_a"))] == [404, 404, 403]


@pytest.mark.parametrize("change", [{"x-amz-meta-org-id": "o2"}, {"x-amz-meta-case-id": "case_z"}, {"content-type": "image/png"}, {"x-amz-meta-eye": "OD"}])
def test_signed_headers_cannot_change(world, change):
    db, c, _ = world
    data = picture(3)
    up = ask(c, [(data, "jpg", None)]).json()["uploads"][0]
    assert put(c, up, data, **change).status_code == 403 and db.images.count_documents({}) == 0


def test_only_the_declared_file_is_accepted(world):
    db, c, app = world
    data = picture(4)
    up = ask(c, [(data, "jpg", None)]).json()["uploads"][0]
    assert put(c, up, data + b"0").status_code == 403                                                     # khác cỡ
    assert put(c, up, data[:-1] + b"0").status_code == 400                                                # cùng cỡ, khác nội dung
    assert c.put(up["url"].replace("up_", "up_0", 1), content=data, headers=up["headers"]).status_code == 403
    assert c.get(up["url"]).status_code == 403                                                            # đường dẫn ghi không đọc được
    store = local_api.LocalFiles("raw", "lake", "out")
    assert c.get(store.url(app.state.db.uploads.find_one()["key"], 60)).status_code == 404                # ảnh gốc không phục vụ
    old = store.put_url("landing/source=upload/o1/up_" + "0" * 32 + ".jpg", -1, 1, "image/jpeg", "0" * 64, {})
    assert c.put(old[0], content=b"x", headers=old[1]).status_code == 403 and db.images.count_documents({}) == 0


@pytest.mark.parametrize("bad", [{"bytes": uploads.MAX_BYTES + 1}, {"bytes": 0}, {"content_type": "image/webp"}, {"sha256": "x"}, {"eye": "L"}])
def test_bad_declarations(world, bad):
    _, c, _ = world
    f = {"sha256": "0" * 64, "bytes": 1, "content_type": "image/png", **bad}
    assert c.post("/uploads", headers=head(), json={"files": [f]}).status_code == 422


def test_rejected_images_tell_why(world):
    _, c, _ = world
    whole = picture(5)
    for data, ext, reason in ((b"khong phai anh", "jpg", "not_image"), (whole[:len(whole) // 2], "jpg", "damaged")):
        send(world, data, ext)
        x = mine(c)[0]
        assert (x["state"], x["reason"], x["prediction"], x["thumb"]) == ("rejected", reason, None, None)


def test_image_of_another_unit_is_not_explained(world):
    db, c, _ = world
    data = picture(6)
    send(world, data)
    send(world, data, who="far")
    x, = mine(c, "far")
    assert (x["state"], x["reason"], x["existed"], x["thumb"], x["prediction"]) == ("not_added", None, False, None, None)
    assert c.get(f"/images/{x['image_id']}", headers=head("far")).status_code == 404
    assert c.post("/uploads/predict", headers=head("far"), json={"upload_ids": [x["upload_id"]]}).json() == {"images": 0}


def test_same_image_again_keeps_the_first_case(world):
    _, c, _ = world
    data = picture(7)
    send(world, data, eye="OS", case_id="case_a")
    send(world, data, eye="OD")
    x, = mine(c)                                                                                          # chỉ hiện lần tải sau cùng
    assert (x["state"], x["existed"], x["eye"], x["case_code"]) == ("ready", True, "OS", "CA-A")


def test_excluded_image(world):
    db, c, _ = world
    send(world, picture(8))
    db.images.update_one({}, {"$set": {"status": "excluded"}})
    x, = mine(c)
    assert (x["state"], x["prediction"], x["thumb"]) == ("excluded", None, None)


def test_waiting_then_lost(world):
    db, c, _ = world
    ask(c, [(picture(9), "jpg", None)])
    assert mine(c)[0]["state"] == "waiting"
    db.uploads.update_one({}, {"$set": {"created_at": datetime.now(timezone.utc) - uploads.LOST - timedelta(seconds=1)}})
    assert mine(c)[0]["state"] == "lost"


def test_failed_prediction_can_be_asked_again(world, monkeypatch):
    db, c, app = world
    up = send(world, picture(10))
    ask_first = lambda: c.post("/uploads/predict", headers=head(), json={"upload_ids": [up["upload_id"]]}).json()["images"]      # noqa: E731
    good = handler.infer
    monkeypatch.setattr(handler, "infer", lambda e, m: {"error": "preprocess_failed"})
    assert ask_first() == 1 and app.state.queue.wait_idle(20) and mine(c)[0]["prediction"] == "failed"
    monkeypatch.setattr(handler, "infer", good)
    assert ask_first() == 1 and app.state.queue.wait_idle(20) and mine(c)[0]["prediction"] == "done"


def test_claim_is_taken_once_and_released_when_the_api_died(world):
    db, _, _ = world
    up = send(world, picture(11))
    u = type("U", (), {"id": "tech", "org_id": "o1"})
    now = uploads.now_utc()
    assert len(uploads.claim(db, u, MODEL, [up["upload_id"]], now)[1]) == 1
    assert uploads.claim(db, u, MODEL, [up["upload_id"]], now)[1] == []                                   # job chưa ghi: vẫn đang giữ chỗ
    assert uploads.states(db, u, MODEL, now)[0]["prediction"] == "running"
    late = now + uploads.CLAIM
    assert uploads.states(db, u, MODEL, late)[0]["prediction"] == "failed" and len(uploads.claim(db, u, MODEL, [up["upload_id"]], late)[1]) == 1


def test_claim_loses_to_a_tab_that_was_faster(world, monkeypatch):
    """Thẻ khác giữ chỗ đúng lúc giữa bước xét trạng thái và bước ghi: không được giành lại."""
    db, _, _ = world
    up = send(world, picture(13))
    u, now, real = type("U", (), {"id": "tech", "org_id": "o1"}), uploads.now_utc(), uploads.states

    def slow(*a):
        out = real(*a)
        db.uploads.update_one({"_id": up["upload_id"]}, {"$set": {"job_id": "job_other", "claimed_at": now}})
        return out
    monkeypatch.setattr(uploads, "states", slow)
    assert uploads.claim(db, u, MODEL, [up["upload_id"]], now)[1] == [] and db.uploads.find_one()["job_id"] == "job_other"


def test_job_states(world):
    """Một ảnh lỗi không kéo ảnh khác theo; job hỏng lúc gửi hoặc nằm im quá lâu thì cho chạy lại."""
    db, c, _ = world
    ups = [send(world, picture(20 + i)) for i in range(2)]
    ids = [db.uploads.find_one({"_id": x["upload_id"]})["image_id"] for x in ups]
    now = uploads.now_utc()
    db.uploads.update_many({}, {"$set": {"job_id": "job_1", "claimed_at": now}})
    db.jobs.insert_one({"_id": "job_1", "type": "infer", "org_id": "o1", "user_id": "tech", "image_ids": ids, "model_version": MODEL, "status": "running", "progress": 0.5,
                        "results": [{"image_id": ids[0], "error": "preprocess_failed"}], "error": None, "simulated": False, "created_at": now, "updated_at": now, "finished_at": None})
    got = lambda: {x["image_id"]: x["prediction"] for x in mine(c)}                                       # noqa: E731
    assert got() == {ids[0]: "failed", ids[1]: "running"}
    db.jobs.update_one({}, {"$set": {"updated_at": now - uploads.STUCK - timedelta(minutes=1)}})
    assert got() == {ids[0]: "failed", ids[1]: "failed"}
    db.jobs.update_one({}, {"$set": {"updated_at": now, "status": "failed", "error": "enqueue_failed", "results": []}})
    assert got() == {ids[0]: "failed", ids[1]: "failed"}


def test_a_new_link_does_not_hide_a_received_image(world):
    db, c, _ = world
    data = picture(14)
    send(world, data)
    ask(c, [(data, "jpg", None)])                                                                         # xin đường dẫn nhưng chưa gửi
    x, = mine(c)
    assert (x["state"], x["prediction"]) == ("ready", "none") and "job_id" not in x


def test_other_units_and_deleted_images_do_not_show(world):
    db, c, _ = world
    send(world, picture(15), case_id="case_a")
    db.images.update_one({}, {"$set": {"case_id": "case_z"}})
    assert mine(c)[0]["case_code"] is None                                                                # mã ca của đơn vị khác
    db.images.update_one({}, {"$set": {"status": "deleted"}})
    assert mine(c)[0]["state"] == "not_added"
    db.users.update_one({"_id": "tech"}, {"$set": {"org_id": "o2"}})                                      # chuyển đơn vị: không mang theo danh sách cũ
    u = type("U", (), {"id": "tech", "org_id": "o2"})
    assert uploads.states(db, u, MODEL, uploads.now_utc()) == []


def test_case_and_eye_need_case_read(world):
    _, c, _ = world
    data = picture(16)
    send(world, data, eye="OD", case_id="case_a")
    send(world, data, who="blind")
    x, = mine(c, "blind")
    assert (x["state"], x["existed"], x["case_code"], x["eye"]) == ("ready", True, None, None)


def test_older_images_still_get_a_prediction(world, monkeypatch):
    monkeypatch.setattr(uploads, "SHOWN", 2)
    db, c, app = world
    ups = [send(world, picture(30 + i)) for i in range(4)]
    assert len(mine(c)) == 4                                                                              # chưa có dự đoán thì cũ vẫn hiện
    c.post("/uploads/predict", headers=head(), json={"upload_ids": [x["upload_id"] for x in ups]})
    assert app.state.queue.wait_idle(20)
    assert [x["upload_id"] for x in mine(c)] == [ups[3]["upload_id"], ups[2]["upload_id"]]


def test_link_rate_and_permission(world, monkeypatch):
    _, c, _ = world
    seen = []
    monkeypatch.setattr(type(world[2].state.cache), "allow", lambda self, user, route, limit: seen.append((route, limit)) or route != "uploads_links")
    r = ask(c, [(b"x", "jpg", None)])
    assert (r.status_code, r.json()["detail"]) == (429, "rate_limited") and ("uploads_links", 30) in seen
    assert c.post("/uploads/predict", headers=head("boss"), json={"upload_ids": ["x"]}).status_code == 403


def test_unassigned_case_is_not_a_link(world):
    db, c, _ = world
    send(world, picture(17))
    i = mine(c)[0]["image_id"]
    assert db.images.find_one()["case_id"] == "case_unassigned" and c.get(f"/images/{i}", headers=head()).json()["case_id"] is None


def test_new_model_means_a_first_prediction_again(world):
    db, c, app = world
    up = send(world, picture(12))
    c.post("/uploads/predict", headers=head(), json={"upload_ids": [up["upload_id"]]})
    assert app.state.queue.wait_idle(20) and mine(c)[0]["prediction"] == "done"
    db.models.update_one({"_id": MODEL}, {"$set": {"_id_old": 1, "status": "retired"}})
    db.models.insert_one({"_id": "m.y:1", "status": "active", "simulated": False, "onnx_file": "model.onnx"})
    assert mine(c)[0]["prediction"] == "none"
    db.models.update_one({"_id": "m.y:1"}, {"$set": {"simulated": True}})
    assert mine(c)[0]["prediction"] == "unavailable"
    assert c.post("/uploads/predict", headers=head(), json={"upload_ids": [up["upload_id"]]}).json()["detail"] == "model_not_servable"


def test_api_without_storage(world):
    c = TestClient(create_app(MONGO_URI, DB, ""))
    r = ask(c, [(b"x", "jpg", None)])
    assert (r.status_code, r.json()["detail"]) == (503, "storage_unavailable") and world[0].uploads.count_documents({}) == 0


def test_limits_match_ingest():
    assert uploads.MAX_BYTES == imaging.MAX_BYTES and set(uploads.EXT.values()) == set(imaging.EXT.values())
    assert base64.b64decode(local_api.put_headers("", "0" * 64, {})["x-amz-checksum-sha256"]) == bytes(32)
