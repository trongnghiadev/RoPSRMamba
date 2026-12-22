"""Ghi ngược split: đúng giá trị, idempotent, không ghi đè document đổi trong lúc chạy, khác tập ảnh thì dừng."""
import os

import pytest

from spark.jobs.j6_write_back import plan, run, target

DB = "rop_test_j6wb"


def test_target_and_plan():
    t = target({"a": "train", "b": "test_external"}, {"c"}, "sv-1")
    assert t == {"a": ("train", "sv-1"), "b": ("test_external", "sv-1"), "c": (None, "sv-1")}
    with pytest.raises(SystemExit):
        target({"a": "train"}, {"a"}, "sv-1")
    with pytest.raises(SystemExit):
        target({"a": "holdout"}, set(), "sv-1")
    with pytest.raises(SystemExit):
        plan({"a": ("train", "v")}, {"a": (None, None), "b": (None, None)})


@pytest.fixture
def db():
    import pymongo
    cl = pymongo.MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"),
                             serverSelectionTimeoutMS=2000)
    try:
        cl.admin.command("ping")
    except Exception:
        pytest.skip("MongoDB không kết nối được")
    cl.drop_database(DB)
    import json
    v = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "seed", "validators.json"), encoding="utf-8"))
    # chỉ kiểm phần split/split_version của validator thật (document test không có các trường bắt buộc khác)
    props = {k: v["images"]["properties"][k] for k in ("split", "split_version")}
    cl[DB].create_collection("images", validator={"$jsonSchema": {"properties": props}}, validationAction="error")
    cl[DB].images.insert_many([{"_id": i} for i in "abc"])
    yield cl[DB]
    cl.drop_database(DB)
    cl.close()


def test_run_idempotent_and_versioned(db):
    s = run(db, {"a": "train", "b": "val"}, {"c"}, "sv-1")
    assert s["written"] == 3 and s["by_split"] == {"train": 1, "val": 1, None: 1}
    assert db.images.find_one({"_id": "b"})["split"] == "val" and db.images.find_one({"_id": "c"})["split"] is None
    assert db.images.find_one({"_id": "a"})["updated_at"] is not None
    assert run(db, {"a": "train", "b": "val"}, {"c"}, "sv-1")["written"] == 0
    s = run(db, {"a": "train", "b": "test"}, {"c"}, "sv-2")             # đổi phiên bản → ghi lại cả 3
    assert s["changed"] == 3 and db.images.find_one({"_id": "b"})["split_version"] == "sv-2"
    assert run(db, {"a": "test_external", "b": "test"}, {"c"}, "sv-2")["written"] == 1
    import pymongo
    with pytest.raises(pymongo.errors.WriteError):
        db.images.update_one({"_id": "a"}, {"$set": {"split": "holdout"}})          # validator chặn giá trị lạ


def test_concurrent_change_is_skipped(db, monkeypatch):
    import spark.jobs.j6_write_back as m
    real = m.apply

    def racing(dbx, changes, now, batch=500):
        dbx.images.update_one({"_id": "a"}, {"$set": {"split": "test"}})   # đổi giữa lúc đọc và lúc ghi
        return real(dbx, changes, now, batch)
    monkeypatch.setattr(m, "apply", racing)
    s = run(db, {"a": "train", "b": "val"}, {"c"}, "sv-1")
    assert s["skipped"] == 1 and db.images.find_one({"_id": "a"})["split"] == "test"
