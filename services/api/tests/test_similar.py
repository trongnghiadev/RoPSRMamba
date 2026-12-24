"""GET /images/{id}/similar: đúng thứ tự, chỉ trong đơn vị, không lộ mã bệnh nhân, không tin bản chép cũ. Database riêng."""
import numpy as np
import pytest
from bson.binary import Binary, BinaryVectorDtype
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app import main, similar
from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, token

DB = "rop_similar_test"
# ảnh: (đơn vị, bệnh nhân, góc so với ảnh hỏi "q")
IMAGES = {"q": ("o1", "s:p1", 0), "same1": ("o1", "s:p1", 1), "same2": ("o1", "s:p1", 2), "a": ("o1", "s:p2", 10), "b": ("o1", "s:p3", 20),
          "c": ("o1", "s:p4", 30), "unknown": ("o1", None, 40), "foreign": ("o2", "s:p9", 0.5)}


def vec(angle):
    return Binary.from_vector([float(np.cos(np.radians(angle))), float(np.sin(np.radians(angle)))], BinaryVectorDtype.FLOAT32)


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    d.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                         for u, o, m in (("doctor", "o1", 0x1FF7), ("no_view", "o1", 0x1FF7 & ~0x20), ("no_result", "o1", 0x1FF7 & ~0x80), ("other", "o2", 0x1FF7))])
    d.images.insert_many([{"_id": i, "org_id": o, "patient_key": p, "status": "ingested", "source": "s", "device": "RetCam", "case_id": f"case_{i}",
                           "source_path": f"{p}/{i}.jpg", "dup_group": "g1" if i in ("q", "b") else None,
                           "labels": {"unified": {"rop_binary": 1, "rop_stage": 2}}} for i, (o, p, _) in IMAGES.items()])
    d.image_vectors.insert_many([{"_id": i, "org_id": o, "status": "ingested", "source": "s", "backbone_version": "bb", "simulated": False, "vec": vec(a)}
                                 for i, (o, _, a) in IMAGES.items()])
    yield d
    cl.drop_database(DB)


def get(db, who="doctor", image="q", **params):
    return TestClient(create_app(MONGO_URI, DB, "")).get(f"/images/{image}/similar", headers=token(db, who), params=params)


def ids(r):
    return [x["image_id"] for x in r.json()["results"]]


def test_order_and_fields(db):
    r = get(db)
    assert r.status_code == 200 and ids(r) == ["a", "b", "c", "unknown"]              # không có cùng bệnh nhân, không có đơn vị khác
    b = r.json()
    assert b["backbone_version"] == "bb" and b["simulated"] is False
    assert b["results"][0] == {"image_id": "a", "score": round(float(np.cos(np.radians(10))), 4), "source": "s", "device": "RetCam", "case_id": "case_a",
                               "label": {"rop_binary": 1, "rop_stage": 2}, "same_patient": False, "duplicate": False, "thumb": None}
    assert [x["duplicate"] for x in b["results"]] == [False, True, False, False] and b["results"][3]["same_patient"] is None
    assert "s:p" not in r.text and ".jpg" not in r.text


def test_same_patient_on_request(db):
    r = get(db, include_same_patient=True, k=3)
    assert ids(r) == ["same1", "same2", "a"] and [x["same_patient"] for x in r.json()["results"]] == [True, True, False]


def test_many_images_of_one_patient_do_not_shorten_the_list(db, monkeypatch):
    monkeypatch.setattr(similar, "SLACK", 0)
    assert ids(get(db, k=2)) == ["a", "b"]


@pytest.mark.parametrize("change", [{"status": "excluded"}, {"status": "deleted"}, {"org_id": "o2"}])
def test_stale_copy_is_not_trusted(db, change):
    db.images.update_one({"_id": "a"}, {"$set": change})                                 # image_vectors chưa kịp cập nhật
    assert ids(get(db)) == ["b", "c", "unknown"]


def test_unknown_patient_of_the_query(db):
    r = get(db, image="unknown")
    assert len(ids(r)) == 6 and {x["same_patient"] for x in r.json()["results"]} == {None}


def test_access(db):
    assert get(db, "no_view").status_code == 403 and get(db, "no_result").status_code == 403
    assert get(db, "other").status_code == 404 and get(db, image="khong_co").status_code == 404
    assert ids(get(db, "other", image="foreign")) == []
    db.images.update_one({"_id": "q"}, {"$set": {"status": "deleted"}})
    assert get(db).status_code == 404


def test_excluded_query_and_other_backbone(db):
    db.images.update_one({"_id": "q"}, {"$set": {"status": "excluded"}})
    db.image_vectors.update_one({"_id": "q"}, {"$set": {"status": "excluded"}})
    db.image_vectors.update_one({"_id": "a"}, {"$set": {"backbone_version": "cu"}})        # hai không gian vector không so được với nhau
    assert ids(get(db)) == ["b", "c", "unknown"]


def test_atlas_mode(db, monkeypatch):
    seen = []

    def fake(db, image_id, k, org_ids, status, atlas):
        seen.append((image_id, org_ids, status, atlas))
        return [{"_id": "same1", "score": 0.9}, {"_id": "foreign", "score": 0.8}, {"_id": "c", "score": 0.7}]
    monkeypatch.setattr(similar, "similar", fake)
    monkeypatch.setenv("VECTOR_SEARCH", "atlas")
    assert ids(get(db)) == ["c"] and seen == [("q", ["o1"], "ingested", True)]


def test_exact_search_is_limited(db, monkeypatch):
    monkeypatch.setattr(main, "EXACT_WAIT", 0.05)
    app = create_app(MONGO_URI, DB, "")
    call = lambda: TestClient(app).get("/images/q/similar", headers=token(db, "doctor"))   # noqa: E731
    for _ in range(main.EXACT_SLOTS):
        app.state.exact_slots.acquire()
    assert (call().status_code, call().json()) == (503, {"detail": "search_busy"})
    app.state.exact_slots.release()
    assert call().status_code == call().status_code == 200                                 # lượt xong thì trả chỗ


def test_no_vector_and_bad_k(db):
    db.image_vectors.delete_one({"_id": "q"})
    assert (get(db).status_code, get(db).json()) == (404, {"detail": "no_vector"})
    assert get(db, k=0).status_code == 422 and get(db, k=51).status_code == 422


def test_simulated_vectors_are_flagged(db):
    db.image_vectors.update_many({}, {"$set": {"simulated": True}})
    assert get(db).json()["simulated"] is True
