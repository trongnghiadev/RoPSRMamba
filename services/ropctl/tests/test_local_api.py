"""API trên máy: ảnh lấy từ thư mục, đường dẫn có chữ ký, Grad-CAM chạy qua hàng đợi trong bộ nhớ. Cần MongoDB."""
import hashlib
import os
import re

import cv2
import numpy as np
import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app import auth, main
from services.inference import handler
from services.ropctl import local_api

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
DB = "rop_local_api_test"
MODEL = "m.x:1"


@pytest.fixture
def world(tmp_path, monkeypatch):
    folder = tmp_path / "raw" / "shenzhen" / "extracted"
    folder.mkdir(parents=True)
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(img, (320, 240), 200, (40, 90, 160), -1)
    ok, buf = cv2.imencode(".jpg", img)
    data = buf.tobytes()
    data = data[:2] + b"\xff\xfe\x00\x0aBW2905.." + data[2:]                # chú thích trong tệp, không được lọt ra
    (folder / "GA41_BW2905.jpg").write_bytes(data)
    image_id = hashlib.sha256(data).hexdigest()
    try:
        cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        cl.drop_database(DB)
    except Exception:
        pytest.skip("không có MongoDB")
    db = cl[DB]
    db.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(0x1FF7), "perm_version": 1, "status": "active"} for u, o in (("doc", "o1"), ("far", "o2"))])
    db.images.insert_one({"_id": image_id, "org_id": "o1", "status": "ingested", "source": "shenzhen", "source_path": "GA41_BW2905.jpg", "case_id": "c",
                          "s3": {"bronze": f"s3://b/objects/bronze/{image_id}.jpg"}})
    db.models.insert_one({"_id": MODEL, "status": "active", "simulated": False, "onnx_file": "model.onnx", "onnx_sha256": "a" * 64})
    for k, v in (("RAW_DIR", tmp_path / "raw"), ("LAKE_DIR", tmp_path / "lake"), ("OUT_DIR", tmp_path / "out")):
        monkeypatch.setenv(k, str(v))
    app = local_api.build(MONGO_URI, DB, "")
    yield db, TestClient(app), app, image_id, data
    app.state.queue.close()
    cl.drop_database(DB)
    cl.close()


def head(who="doc"):
    return {"Authorization": f"Bearer {auth.mint(who, 1)}"}


def test_preview_is_the_model_input_and_never_the_original(world):
    _, c, _, image_id, data = world
    url = c.get(f"/images/{image_id}", headers=head()).json()["preview"]
    r = c.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == handler.silver(data)["png"]
    assert cv2.imdecode(np.frombuffer(r.content, np.uint8), 1).shape == (512, 512, 3) and b"BW2905" not in r.content
    assert "BW2905" not in url and c.get(f"/images/{image_id}", headers=head("far")).status_code == 404


def test_preview_version_matches_preprocessing():
    assert main.PREVIEW_PV == handler.PREPROCESS_VERSION


def test_link_is_bound_to_one_file_and_expires(world):
    _, c, _, image_id, _ = world
    url = c.get(f"/images/{image_id}", headers=head()).json()["preview"]
    bronze = url.replace("silver/pv%3Dpv-0.1", "bronze").replace(".png", ".jpg")
    assert bronze != url and c.get(bronze).status_code == 403
    assert c.get(re.sub(r"until=\d+", "until=9999999999", url)).status_code == 403
    assert c.get(url.split("?")[0]).status_code == 422
    store = local_api.LocalFiles("raw", "lake", "out")
    assert c.get(store.url(f"objects/thumbs/{image_id}.webp", 60)).headers["content-type"] == "image/webp"
    assert c.get(store.url(f"objects/thumbs/{image_id}.webp", -1)).status_code == 403
    assert c.get(store.url("objects/thumbs/" + "0" * 64 + ".webp", 60)).status_code == 404


@pytest.mark.parametrize("key", ["../secret", "outputs/../../x/gradcam.webp", "outputs/j/" + "a" * 64 + "/../../x.webp", "landing/source=ostrava/a.jpg"])
def test_only_known_keys_are_read(world, key):
    store = local_api.LocalFiles("raw", "lake", "out")
    with pytest.raises(FileNotFoundError):
        store.read(key)
    with pytest.raises(ValueError):
        store.write(key, b"", "")


def test_changed_file_is_not_served(world, tmp_path):
    _, c, _, image_id, _ = world
    url = c.get(f"/images/{image_id}", headers=head()).json()["preview"]
    (tmp_path / "raw" / "shenzhen" / "extracted" / "GA41_BW2905.jpg").write_bytes(b"khac")
    assert c.get(url).status_code == 404


def test_gradcam_runs_through_the_queue(world, monkeypatch):
    db, c, app, image_id, _ = world
    db.predictions.insert_one({"_id": "p", "image_id": image_id, "model_version": MODEL, "onnx_sha256": "a" * 64, "silver_sha256": "s", "probs": {"ensemble": 0.9}, "gradcam_key": None})
    monkeypatch.setattr(handler, "explain", lambda e, m: {"prob": 0.9, "silver_sha256": "s", "layer": "L", "peak": 1.0, "share": 0.5, "webp": b"RIFF"})
    assert c.get(f"/images/{image_id}/gradcam", headers=head()).status_code == 404
    job = c.post(f"/images/{image_id}/gradcam", headers=head()).json()["job_id"]
    assert app.state.queue.wait_idle(10) and c.get(f"/jobs/{job}", headers=head()).json()["status"] == "succeeded"
    g = c.get(f"/images/{image_id}/gradcam", headers=head()).json()
    assert (g["share"], g["empty"]) == (0.5, False) and c.get(g["url"]).content == b"RIFF"
