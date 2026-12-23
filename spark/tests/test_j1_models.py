"""Đăng ký mô hình: gói sai thì không nhận, phiên bản đã có không bị ghi đè, không đụng trạng thái do API quản lý."""
import json
import os
from datetime import datetime, timezone

import pytest

from spark.jobs import j1_models as j

DB = "rop_test_j1m"
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
METRICS = {"served": "fp32", "n": 10, "config": {"size": 512}, "val": {"fp32": {"auc": 0.9, "auc_ci95": [0.8, 0.95]}}}


def package(lake, version="abc123", weights=b"onnx", metrics=METRICS, **over):
    d = os.path.join(lake, "landing", "_colab", "kind=model", "dv=dv-1", "model=net.a_in1k", f"version={version}")
    os.makedirs(d, exist_ok=True)
    for name, b in (("model.onnx", weights), ("metrics.json", json.dumps(metrics).encode()), ("model_card.md", b"# net")):
        with open(os.path.join(d, name), "wb") as f:
            f.write(b)
    files = {n: j.sha256_file(os.path.join(d, n)) for n in ("model.onnx", "metrics.json", "model_card.md")}
    m = {"kind": "model", "complete": True, "model_name": "net.a_in1k", "model_version": version, "data_version": "dv-1",
         "preprocess_version": "pv-0.1", "onnx_file": "model.onnx", "onnx_sha256": files["model.onnx"], "train_code_sha256": "0" * 64,
         "files": files, **over}
    with open(os.path.join(d, "_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(m, f)
    return d


def test_check_accepts_a_complete_package(tmp_path):
    m, why = j.check(package(str(tmp_path)))
    assert why is None and m["model_version"] == "abc123"


@pytest.mark.parametrize("over", [
    {"complete": False}, {"kind": "model_smoke"}, {"data_version": "dv-2"}, {"model_version": "khac"}, {"onnx_sha256": "0" * 64},
    {"onnx_file": "khac.onnx"}, {"files": {}}, {"files": {"../../ngoai.txt": "0" * 64}}, {"model_name": ".."},
    {"preprocess_version": None}, {"train_code_sha256": None}])
def test_check_rejects(tmp_path, over):
    assert j.check(package(str(tmp_path), **over))[0] is None


def test_check_rejects_changed_or_missing_file(tmp_path):
    d = package(str(tmp_path))
    with open(os.path.join(d, "model.onnx"), "ab") as f:
        f.write(b"x")
    assert "model.onnx" in j.check(d)[1]
    os.remove(os.path.join(d, "model.onnx"))
    assert "model.onnx" in j.check(d)[1]
    os.remove(os.path.join(d, "_manifest.json"))
    assert j.check(d)[0] is None


def test_check_rejects_broken_json(tmp_path):
    d = package(str(tmp_path))
    with open(os.path.join(d, "_manifest.json"), "w") as f:
        f.write('{"kind": "model", ')
    assert "hỏng" in j.check(d)[1]
    d = package(str(tmp_path), version="b", metrics={"n": 1})
    assert "metrics.json" in j.check(d)[1]


def test_publish_never_overwrites(tmp_path):
    lake = str(tmp_path)
    d = package(lake)
    m = j.check(d)[0]
    os.makedirs(os.path.join(lake, "models", "net.a_in1k", "abc123.tmp"))          # lần trước chép dở
    assert j.publish(d, m, lake) is True and j.publish(d, m, lake) is False
    assert sorted(os.listdir(os.path.join(lake, "models", "net.a_in1k"))) == ["abc123"]
    d = package(lake, weights=b"khac")
    with pytest.raises(ValueError):
        j.publish(d, j.check(d)[0], lake)
    with open(os.path.join(lake, "models", "net.a_in1k", "abc123", "model.onnx"), "rb") as f:
        assert f.read() == b"onnx"


@pytest.fixture
def db():
    import pymongo
    cl = pymongo.MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"), serverSelectionTimeoutMS=2000)
    try:
        cl.admin.command("ping")
    except Exception:
        pytest.skip("MongoDB không kết nối được")
    cl.drop_database(DB)
    d = cl[DB]
    seed = os.path.join(os.path.dirname(__file__), "..", "..", "seed", "validators.json")
    with open(seed, encoding="utf-8") as f:
        d.create_collection("models", validator={"$jsonSchema": json.load(f)["models"]}, validationLevel="strict")
    d.users.insert_many([{"_id": "u1", "status": "active"}, {"_id": "u2", "status": "disabled"}])
    yield d
    cl.drop_database(DB)
    cl.close()


def test_register_creates_candidate_once_and_keeps_activation(db, tmp_path):
    m = j.check(package(str(tmp_path)))[0]
    assert j.register(db, m, METRICS, "u1", NOW) is True
    doc = db.models.find_one({"_id": "net.a_in1k:abc123"})
    assert (doc["status"], doc["uploaded_by"], doc["activated_by"], doc["metrics"]["auc_val"]) == ("candidate", "u1", None, 0.9)
    db.models.update_one({"_id": doc["_id"]}, {"$set": {"status": "active", "activated_by": "u9"}})
    assert j.register(db, m, METRICS, "u1", NOW) is False
    doc = db.models.find_one({"_id": doc["_id"]})
    assert (doc["status"], doc["activated_by"]) == ("active", "u9")
    with pytest.raises(ValueError):
        j.register(db, {**m, "onnx_sha256": "1" * 64}, METRICS, "u1", NOW)


def test_bad_package_does_not_block_the_others(db, tmp_path):
    lake = str(tmp_path)
    j.publish(package(lake, "b"), j.check(package(lake, "b"))[0], lake)
    dirs = [package(lake, "a"), package(lake, "b", weights=b"khac"), package(lake, "c", complete=False), package(lake, "d")]
    rows, bad = j.process(dirs, db, "u1", NOW, lake, log=lambda s: None)
    assert ([r[1] for r in rows], bad) == (["a", "d"], 2)
    assert {d["model_version"] for d in db.models.find()} == {"a", "d"}
    assert len(rows[0]) == len(j.SCHEMA.split(", "))


@pytest.mark.parametrize("user", ["u2", "khong_co"])
def test_needs_an_active_user(db, tmp_path, user):
    lake = str(tmp_path)
    with pytest.raises(SystemExit):
        j.process([package(lake)], db, user, NOW, lake)
    assert db.models.count_documents({}) == 0 and not os.path.exists(os.path.join(lake, "models"))
