"""Ghi ngược dup_group: chỉ ghi phần đổi, idempotent, không ghi đè document đổi trong lúc chạy, khác tập ảnh thì dừng."""
from datetime import datetime, timezone

import pytest

from spark.jobs.j4_write_back import apply, plan, sync_vectors

DB = "rop_test_j4wb"


def test_plan_only_changes():
    old = {"a": None, "b": "dg_x", "c": "dg_x", "d": None}
    new = {"a": "dg_a", "b": None, "c": "dg_y", "d": None}
    assert plan(new, old) == [("a", None, "dg_a"), ("b", "dg_x", None), ("c", "dg_x", "dg_y")]
    assert plan(old, old) == []


def test_plan_rejects_different_image_sets():
    with pytest.raises(SystemExit):
        plan({"a": None}, {"a": None, "b": None})


@pytest.fixture
def db():
    import os

    import pymongo
    cl = pymongo.MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"),
                             serverSelectionTimeoutMS=2000)
    try:
        cl.admin.command("ping")
    except Exception:
        pytest.skip("MongoDB không kết nối được")
    cl.drop_database(DB)
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    d = cl[DB]
    d.images.insert_many([{"_id": "a", "dup_group": None, "updated_at": t0},
                          {"_id": "b", "dup_group": "dg_x", "dup_summary": {"group_size": 2}, "updated_at": t0},
                          {"_id": "c", "dup_group": "dg_x", "dup_summary": {"group_size": 2}, "updated_at": t0}])
    d.image_vectors.insert_many([{"_id": i, "dup_group": g} for i, g in (("a", None), ("b", "dg_x"), ("c", "dg_x"))])
    yield d
    cl.drop_database(DB)
    cl.close()


def test_apply_writes_and_is_idempotent(db):
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    new = {"a": "dg_a", "b": None, "c": "dg_a"}
    old = {x["_id"]: x["dup_group"] for x in db.images.find()}
    assert apply(db, plan(new, old), now) == (3, 0)
    assert sync_vectors(db, now) == 3
    got = {x["_id"]: x for x in db.images.find()}
    assert {k: v["dup_group"] for k, v in got.items()} == new
    assert "dup_summary" not in got["b"] and "dup_summary" in got["c"]
    assert all(v["updated_at"].replace(tzinfo=timezone.utc) == now for v in got.values())
    assert {x["_id"]: x["dup_group"] for x in db.image_vectors.find()} == new
    old2 = {x["_id"]: x["dup_group"] for x in db.images.find()}
    assert plan(new, old2) == []


def test_apply_skips_document_changed_meanwhile(db):
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    old = {x["_id"]: x["dup_group"] for x in db.images.find()}
    changes = plan({"a": "dg_a", "b": "dg_x", "c": "dg_x"}, old)
    db.images.update_one({"_id": "a"}, {"$set": {"dup_group": "dg_manual"}})   # người khác sửa sau khi đọc
    assert apply(db, changes, now) == (0, 1)
    assert db.images.find_one({"_id": "a"})["dup_group"] == "dg_manual"
    assert sync_vectors(db, now) == 1                                            # vector theo images: dg_manual
    assert db.image_vectors.find_one({"_id": "a"})["dup_group"] == "dg_manual"


def test_rerun_repairs_stale_vectors(db):
    """images đã đúng nhưng ghi vector hỏng giữa chừng: lần chạy sau không còn gì để ghi ở images, vẫn sửa vector."""
    now = datetime(2026, 12, 22, 0, 0, 0, 123456, tzinfo=timezone.utc)                  # có micro giây
    new = {"a": "dg_a", "b": None, "c": "dg_a"}
    old = {x["_id"]: x["dup_group"] for x in db.images.find()}
    apply(db, plan(new, old), now)                                                      # vector chưa ghi
    assert plan(new, {x["_id"]: x["dup_group"] for x in db.images.find()}) == []
    assert sync_vectors(db, now) == 3 and sync_vectors(db, now) == 0
    assert {x["_id"]: x["dup_group"] for x in db.image_vectors.find()} == new
