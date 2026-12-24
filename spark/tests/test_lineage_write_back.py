"""Đưa data_versions về MongoDB: chỉ phiên bản đã có tag, chạy lại không đổi gì, khác nội dung thì dừng."""
import os
from datetime import datetime

import pytest

from spark.jobs.lineage_write_back import documents, write_train_code, write_versions

DB = "rop_test_lineage"
SNAP = 8246263652255271777


def row(dv, snap=SNAP, **kw):
    return {"data_version": dv, "manifest_snapshot": snap, "checksum": "k", "contract_run_id": "r", "split_version": "sp", "preprocess_version": "pv",
            "external_source": "shenzhen", "counts": '{"train": 3}', "code_commit": "abc", "created_at": datetime(2026, 12, 22), **kw}


def test_only_tagged_versions():
    docs = documents([row("dv-1"), row("dv-2"), row("dv-3", 5)], {"dv-1": SNAP, "dv-3": 6})
    assert [d["_id"] for d in docs] == ["dv-1"] and docs[0]["counts"] == {"train": 3} and docs[0]["created_at"].tzinfo is not None


@pytest.fixture
def db():
    import pymongo
    cl = pymongo.MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"), serverSelectionTimeoutMS=2000)
    try:
        cl.admin.command("ping")
    except Exception:
        pytest.skip("MongoDB không kết nối được")
    cl.drop_database(DB)
    yield cl[DB]
    cl.drop_database(DB)
    cl.close()


def test_versions_are_immutable(db):
    docs = documents([row("dv-1")], {"dv-1": SNAP})
    assert write_versions(db, docs) == 1 and write_versions(db, docs) == 0
    before = db.data_versions.find_one()
    assert before["manifest_snapshot"] == SNAP
    with pytest.raises(SystemExit, match="checksum"):
        write_versions(db, documents([row("dv-1", checksum="khac")], {"dv-1": SNAP}))
    assert db.data_versions.find_one() == before


def test_train_code_only_fills_the_same_file(db):
    db.models.insert_many([{"_id": "m:1", "onnx_sha256": "a"}, {"_id": "m:2", "onnx_sha256": "b"}, {"_id": "m:3", "onnx_sha256": "c", "train_code_sha256": "cu"}])
    rows = [("m", "1", "a", "x"), ("m", "2", "khac", "x"), ("m", "3", "c", "x"), ("m", "4", "d", "x")]
    assert write_train_code(db, rows) == (1, ["m:2", "m:3", "m:4"]) and write_train_code(db, rows)[0] == 0
    assert {d["_id"]: d.get("train_code_sha256") for d in db.models.find()} == {"m:1": "x", "m:2": None, "m:3": "cu"}
