"""GET /images/{id}/lineage: đủ mắt xích, nêu đúng chỗ đứt, không lộ dữ liệu. Database riêng, không cần dump."""
from datetime import datetime, timezone

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, token

DB = "rop_lineage_test"
NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)
SNAP = 8246263652255271777                       # lớn hơn 2^53
PATH = "999_X_GA00_BW0000.jpg"                 # bịa, theo kiểu tên tệp của bộ Ostrava


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    d.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                         for u, o, m in (("doctor", "o1", 0x1FF7), ("admin", "o1", 0xE009), ("other", "o2", 0x1FF7))])
    d.images.insert_one({"_id": "a", "org_id": "o1", "status": "ingested", "source": "ostrava", "source_path": PATH, "patient_key": "ostrava:999",
                         "s3": {"landing": f"s3://lake/landing/{PATH}"}, "split": "val", "split_version": "sp-0.1", "ingested_at": NOW,
                         "labels": {"raw": {"DG": 11}, "unified": {"rop_binary": 0, "mapping_version": "lm-0.1"}}})
    d.models.insert_many([{"_id": i, "status": s, "simulated": False, "onnx_file": "model.onnx", "onnx_sha256": "f" * 64, "data_version": "dv-1",
                           "preprocess_version": "pv-0.1", "train_code_sha256": "c" * 64, "uploaded_by": "u", "metrics": {}, "created_at": NOW}
                          for i, s in (("m:2", "active"), ("m:1", "retired"))])
    d.data_versions.insert_one({"_id": "dv-1", "manifest_snapshot": Int64(SNAP), "checksum": "k", "contract_run_id": "r", "split_version": "sp-0.1",
                                "preprocess_version": "pv-0.1", "external_source": "shenzhen", "counts": {"train": 3}, "code_commit": "abc",
                                "created_at": NOW})
    d.predictions.insert_many([{"_id": f"p{k}", "image_id": "a", "model_version": f"m:{k}", "org_id": "o1", "job_id": "j", "data_version": "dv-1",
                                "onnx_sha256": "f" * 64, "preprocess_version": "pv-0.1", "silver_sha256": "s", "probs": {"ensemble": 0.2},
                                "pred": "no_rop", "threshold": 0.5, "calibrated": False, "simulated": False, "created_at": NOW} for k in (1, 2)])
    yield d
    cl.drop_database(DB)


def get(db, who="doctor", image="a", **params):
    return TestClient(create_app(MONGO_URI, DB, "")).get(f"/images/{image}/lineage", headers=token(db, who), params=params)


def test_full_chain(db):
    r = get(db)
    b = r.json()
    assert r.status_code == 200 and b["complete"] is True and b["problems"] == []
    assert (b["prediction"]["id"], b["model"]["id"], b["data_version"]["id"], b["image"]["sha256"]) == ("p2", "m:2", "dv-1", "a")
    assert b["model"]["onnx_sha256"] == b["prediction"]["onnx_sha256"] == "f" * 64 and b["model"]["train_code_sha256"] == "c" * 64
    assert (b["data_version"]["code_commit"], b["data_version"]["checksum"]) == ("abc", "k")
    assert b["data_version"]["manifest_snapshot"] == str(SNAP)
    assert b["image"]["in_training_set"] is False and b["image"]["current_label_mapping_version"] == "lm-0.1"


def test_older_model(db):
    b = get(db, model_version="m:1").json()
    assert b["prediction"]["id"] == "p1" and b["model"]["status"] == "retired"
    assert get(db, model_version="m:9").json() == {"detail": "no_prediction"}


def test_no_file_names_or_patient_codes(db):
    t = get(db).text
    assert all(s not in t for s in ("GA00", "ostrava:999", "landing", "uploaded_by"))


@pytest.mark.parametrize("coll, change, why", [
    ("predictions", {"$set": {"onnx_sha256": "0" * 64}}, "model_file_mismatch"), ("predictions", {"$unset": {"onnx_sha256": 1}}, "model_file_mismatch"),
    ("predictions", {"$set": {"preprocess_version": "pv-9"}}, "preprocess_version_mismatch"),
    ("predictions", {"$set": {"simulated": True}}, "simulated_prediction"), ("predictions", {"$unset": {"simulated": 1}}, "simulated_prediction"),
    ("predictions", {"$unset": {"silver_sha256": 1}}, "input_checksum_unknown"),
    ("data_versions", {"$set": {"preprocess_version": "pv-9"}}, "training_preprocess_mismatch"),
    ("data_versions", {"$set": {"checksum": None}}, "data_checksum_unknown"), ("data_versions", {"$set": {"code_commit": None}}, "data_code_unknown"),
    ("models", {"$unset": {"train_code_sha256": 1}}, "training_code_unknown"), ("models", {"$set": {"data_version": "dv-2"}}, "data_version_mismatch")])
def test_broken_link_is_named(db, coll, change, why):
    db[coll].update_many({}, change)
    b = get(db).json()
    assert b["complete"] is False and b["problems"] == [why]


def test_missing_documents(db):
    db.data_versions.delete_many({})
    b = get(db).json()
    assert b["problems"] == ["data_version_not_found"] and b["data_version"] is None and b["image"]["in_training_set"] is None
    db.models.delete_one({"_id": "m:1"})
    b = get(db, model_version="m:1").json()
    assert b["model"] is None and "model_not_found" in b["problems"]


@pytest.mark.parametrize("split, version, want", [("train", "sp-0.1", True), ("test", "sp-0.1", False), (None, "sp-0.1", None), ("train", "sp-0.2", None)])
def test_training_membership(db, split, version, want):
    db.images.update_one({"_id": "a"}, {"$set": {"split": split, "split_version": version}})
    assert get(db).json()["image"]["in_training_set"] is want


def test_access(db):
    assert get(db, "admin").status_code == 403 and get(db, "other").status_code == 404 and get(db, image="khong_co").status_code == 404
    db.images.update_one({"_id": "a"}, {"$set": {"status": "deleted"}})
    assert get(db).status_code == 404
