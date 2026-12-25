"""Đưa data_versions và pipeline_runs về MongoDB: chỉ phiên bản đã có tag, chạy lại không đổi gì, khác nội dung thì dừng."""
import os
from datetime import datetime

import pytest

from spark.jobs.lineage_write_back import documents, error_kind, step_documents, write_steps, write_train_code, write_versions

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


def step(**kw):
    return {"run_id": "r1", "step": "j6", "attempt": 1, "engine": "local", "status": "succeeded", "exit_code": 0, "error": None, "started_at": datetime(2026, 12, 22, 1), "ended_at": datetime(2026, 12, 22, 2),
            "seconds": 3600.0, "cores": 8, "vcpu_hours": 8.0, "output_table": "local.gold.manifest", "output_rows": 5, "output_snapshot": SNAP, "code_commit": "abc", **kw}


def test_error_text_never_leaves_the_lakehouse():
    trace = 'Traceback (most recent call last):\n  File "/work/x.py", line 3, in main\njava.io.IOException: /landing/001_F_GA41_BW2905.jpg\npy4j.protocol.Py4JJavaError: lỗi ở 001_F_GA41_BW2905.jpg\n\tat org.x.Y(Z.java)\n'
    assert error_kind("failed", trace) == "Py4JJavaError" and error_kind("failed", "ValueError") == "ValueError"
    assert error_kind("failed", "cụt giữa chừng 001_F") is None and error_kind("stopped", "nhãn lạ: ['001_F']") is None and error_kind("succeeded", None) is None
    java = "py4j.protocol.Py4JJavaError: lỗi\n: org.apache.spark.SparkException: hỏng\n" + "\tat org.x.Y(Z.java)\n" * 200 + "Caused by: java.io.IOException: /landing/001_F.jpg\n\tat a.B(C.java)\n"
    assert error_kind("failed", java[-2000:]) == "IOException"          # step.py chỉ giữ 2.000 chữ cuối, dòng Py4JJavaError đã bị cắt
    assert "BW2905" not in str(step_documents([step(status="failed", error=trace)], datetime(2026, 12, 23)))


def test_steps_are_added_once(db):
    db.pipeline_runs.insert_one({"_id": "b", "kind": "bench"})
    rows = [step(), step(started_at=datetime(2026, 12, 22, 3))]          # chạy tiếp cùng run_id: lần thử lại là 1
    assert write_steps(db, step_documents(rows, datetime(2026, 12, 23))) == 2 and write_steps(db, step_documents(rows, datetime(2026, 12, 24))) == 0
    d = db.pipeline_runs.find_one({"kind": "step"})
    assert d["output_snapshot"] == SNAP and d["copied_at"] == datetime(2026, 12, 23) and db.pipeline_runs.count_documents({}) == 3


def test_train_code_only_fills_the_same_file(db):
    db.models.insert_many([{"_id": "m:1", "onnx_sha256": "a"}, {"_id": "m:2", "onnx_sha256": "b"}, {"_id": "m:3", "onnx_sha256": "c", "train_code_sha256": "cu"}])
    rows = [("m", "1", "a", "x"), ("m", "2", "khac", "x"), ("m", "3", "c", "x"), ("m", "4", "d", "x")]
    assert write_train_code(db, rows) == (1, ["m:2", "m:3", "m:4"]) and write_train_code(db, rows)[0] == 0
    assert {d["_id"]: d.get("train_code_sha256") for d in db.models.find()} == {"m:1": "x", "m:2": None, "m:3": "cu"}
