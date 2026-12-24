"""Phát lại trọn luồng với ảnh tổng hợp và suy luận giả: ingest, API, worker, drift và bộ đếm là mã thật. Cần MongoDB, Redis."""
import os

import cv2
import numpy as np
import pytest
import redis
from pymongo import MongoClient

from services.api.app.locks import Lock
from services.ropctl.plan import Item, with_incident
from services.ropctl import replay
from services.ropctl.replay import Busy, Replay
from spark.drift.online import build_reference
from spark.qc.measure import QC_VERSION, measure

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
REDIS_URL = os.environ.get("REDIS_TEST_URL", "redis://localhost:6379/15").rsplit("/", 1)[0]
ORG, DB, REDIS_DB = "org_shenzhen", "rop_replay_test", 15
MODEL = {"_id": "m.x:1", "model_name": "m.x", "model_version": "1", "onnx_file": "model.onnx", "onnx_sha256": "a" * 64, "data_version": "dv",
         "metrics": {}, "status": "active", "uploaded_by": "a", "activated_by": "b", "simulated": False}


@pytest.fixture
def rds(monkeypatch):
    monkeypatch.setattr(replay, "DB", DB)
    monkeypatch.setattr(replay, "REDIS_DB", REDIS_DB)
    r = redis.Redis.from_url(f"{REDIS_URL}/{REDIS_DB}", decode_responses=True)
    try:
        r.ping()
        MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000).admin.command("ping")
    except Exception:
        pytest.skip("không có MongoDB hoặc Redis")
    yield r
    MongoClient(MONGO_URI).drop_database(DB)
    for k in [*r.scan_iter(f"*{ORG}*")]:
        r.delete(k)


@pytest.fixture
def world(tmp_path):
    """24 ảnh sáng vừa; ảnh máy khác to hơn."""
    rng = np.random.default_rng(0)
    folder = tmp_path / "raw" / "shenzhen" / "extracted"
    folder.mkdir(parents=True)
    for k in range(24):
        cv2.imwrite(str(folder / f"t{k:02d}.png"), rng.integers(60, 180, (48, 64, 3), np.uint8))
    cv2.imwrite(str(folder / "neo.png"), rng.integers(60, 180, (96, 128, 3), np.uint8))
    rows = {"brightness": [120.0] * 20, "blur_lapvar": [1e4] * 20, "resolution": ["64x48"] * 20}
    baseline = {"qc_version": QC_VERSION, "window": 4, "consecutive": 2, "orgs": {ORG: {"reference": build_reference(rows), "thresholds": {"resolution": 0.2}}}}
    return tmp_path, baseline


def make(world, items, infer=None, **kw):
    tmp, baseline = world

    def fake(e):
        with open(tmp / "s3" / e["image_key"], "rb") as f:
            q = measure(f.read())
        return {"flags": [], "preprocess_version": "pv", "silver_sha256": "s", "models": [{"prob": 0.9}],
                "qc": {k: q[k] for k in ("width", "height", "brightness", "blur_lapvar")}}
    return Replay(items, infer or fake, MODEL, str(tmp / "s3"), str(tmp / "raw"), MONGO_URI, REDIS_URL, baseline, infer_workers=1, **kw)


ITEMS = [Item(k * 0.02, ORG, f"case_{k // 4}", "shenzhen", f"t{k:02d}.png", infer=k != 3) for k in range(24)]


def test_whole_flow_with_a_camera_change(world, rds):
    items = with_incident(ITEMS, ORG, "camera", 12, [("shenzhen", "neo.png")])
    out = make(world, items).run()
    o = out["orgs"][ORG]
    assert (out["drained"], out["missing"], out["rejected"], out["refused"], out["dlq"]) == (True, 0, 0, 0, {"ingest": 0, "infer": 0})
    assert (o["uploaded"], o["asked"], o["predicted"], o["rop"], o["live_done"]) == (24, 23, 23, 23, 23)
    assert o["false_alarm_images"] == 0 and o["incident"]["images"] == 12       # một ảnh nguồn, mười hai ảnh khác nhau
    assert 4 < o["incident"]["detected_after"] <= 12
    assert MongoClient(MONGO_URI)[DB].images.find_one({"org_id": ORG})["case_id"].startswith("case_")
    again = make(world, ITEMS).run()["orgs"][ORG]                # lần sau bắt đầu lại từ đầu
    assert (again["predicted"], again["live_done"], again["false_alarm_images"]) == (23, 23, 0)
    assert rds.get(f"lock:replay:{ORG}") is None


def test_one_replay_per_org(world, rds):
    other = Lock(rds, f"replay:{ORG}", 60000)
    assert other.acquire()
    with pytest.raises(Busy):
        make(world, ITEMS).run()
    other.release()


def test_stops_when_the_lock_is_lost(world, rds):
    late = [*ITEMS[:2], Item(30, ORG, "case_9", "shenzhen", "t09.png")]
    r = make(world, late, lock_ttl=300)
    keep = r._tick

    def steal():
        rds.set(f"lock:replay:{ORG}", "phiên khác")
        keep()
    r._tick = steal
    with pytest.raises(SystemExit, match="mất khóa"):
        r.run()
    assert rds.get(f"lock:replay:{ORG}") == "phiên khác"


def test_failures_are_reported(world, rds):
    def broken(e):
        raise ConnectionError("mô hình")
    out = make(world, ITEMS[:3], broken).run()
    assert out["dlq"]["infer"] == 3 and out["missing"] == 3 and out["drained"]


def test_two_orgs_can_have_the_same_incident(world, rds):
    """Cùng ảnh máy mới gán cho hai đơn vị phải thành hai ảnh khác nhau, kể cả khi chạy ở hai phiên."""
    pool = [("shenzhen", "neo.png")]
    make(world, with_incident(ITEMS[:6], ORG, "camera", 3, pool)).run()
    other = [Item(x.at, "org_farfum", x.case_id, x.source, x.path) for x in ITEMS[6:12]]
    out = make(world, with_incident(other, "org_farfum", "camera", 3, pool)).run()
    assert (out["refused"], out["missing"], out["orgs"]["org_farfum"]["predicted"]) == (0, 0, 6)
    assert MongoClient(MONGO_URI)[DB].predictions.count_documents({"org_id": ORG}) == 5         # phiên trước còn nguyên


def test_another_model_waits_for_the_running_replay(world, rds):
    make(world, ITEMS[:1]).run()
    assert Lock(rds, "replay:org_farfum", 60000).acquire()
    r = make(world, ITEMS[:1])
    r.model = {**MODEL, "_id": "m.x:2", "model_version": "2"}
    with pytest.raises(Busy, match="org_farfum"):
        r.run()
    assert MongoClient(MONGO_URI)[DB].models.find_one()["_id"] == "m.x:1"
    rds.delete("lock:replay:org_farfum", "fence:replay:org_farfum")


@pytest.mark.parametrize("url", ["redis://h:6379", "redis://h:6379/0", "redis://h:6379/0?protocol=3", "rediss://h:6379?ssl_cert_reqs=none", "redis://h/3?db=0"])
def test_redis_url_always_points_to_its_own_db(url):
    kw = redis.ConnectionPool.from_url(replay.own_redis(url)).connection_kwargs
    assert kw["db"] == replay.REDIS_DB and kw["host"] == "h"


def test_other_redis_urls_are_refused():
    with pytest.raises(SystemExit):
        replay.own_redis("unix:///tmp/redis.sock?db=0")


def test_an_old_alarm_is_not_a_detection(world, rds):
    """Báo bật từ trước sự cố rồi tắt, sau đó bật lại: chỉ lần bật lại mới tính."""
    r = make(world, with_incident(ITEMS, ORG, "camera", 10, [("shenzhen", "neo.png")]))
    seen = []

    class Script:
        orgs = {ORG: None}

        def observe(self, org, image_id, qc):
            seen.append(image_id)
            return ["resolution"] if 5 <= len(seen) <= 12 or len(seen) >= 18 else []
    r.monitor = Script()
    got = r.run()["orgs"][ORG]["incident"]
    assert got["alarm_already_on"] is True and 6 <= got["detected_after"] <= 9
