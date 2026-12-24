"""image_vectors: vector thật thay vector giả lập, idempotent, trường lọc lấy từ images; tìm ca tương tự có lọc org."""
import os

import numpy as np
import pytest

from spark.common.vector_search import pipeline, similar
from spark.jobs.vectors_write_back import run

DB = "rop_test_vectors"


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
    d = cl[DB]
    d.images.insert_many([{"_id": f"i{k:02d}", "org_id": "org_a" if k < 15 else "org_b", "source": "s", "status": "ingested",
                           "dup_group": None, "labels": {"unified": {"rop_binary": k % 2, "rop_stage": None}}}
                          for k in range(20)])
    d.image_vectors.insert_many([{"_id": f"i{k:02d}", "org_id": "org_a", "backbone_version": "sim-random-0",
                                  "simulated": True, "vec": None} for k in range(20)])
    yield d
    cl.drop_database(DB)
    cl.close()


def vecs(n=20, dim=8, seed=0):
    r = np.random.default_rng(seed)
    v = r.normal(size=(n, dim)) + 5
    v[1] = v[0] + 0.01                               # i01 gần như trùng i00
    return v


def test_write_back_replaces_simulated_and_is_idempotent(db):
    ids = [f"i{k:02d}" for k in range(20)]
    s = run(db, ids, vecs(), backbone="bb", pv="pv-x")
    assert s["written"] == 20 and s["still_simulated"] == 0 and s["images_without_vector"] == 0
    d = db.image_vectors.find_one({"_id": "i17"})
    assert d["org_id"] == "org_b" and d["label"] == {"rop_binary": 1, "rop_stage": None} and d["backbone_version"] == "bb"
    v = np.asarray(d["vec"].as_vector().data)
    assert len(v) == 8 and abs(np.linalg.norm(v) - 1) < 1e-5
    sp = db.vector_spaces.find_one({"_id": "bb:pv-x"})
    assert sp["n"] == 20 and len(sp["mean"].as_vector().data) == 8
    assert run(db, ids, vecs(), backbone="bb", pv="pv-x")["written"] == 0
    db.images.update_one({"_id": "i03"}, {"$set": {"status": "quarantined"}})
    assert run(db, ids, vecs(), backbone="bb", pv="pv-x")["written"] == 1      # trường lọc đổi → ghi lại đúng ảnh đó
    assert run(db, ids[:-1], vecs()[:-1], backbone="bb", pv="pv-x")["images_without_vector"] == 1
    db.images.update_one({"_id": "i05"}, {"$set": {"status": "deleted"}})
    s = run(db, ids, vecs(), backbone="bb", pv="pv-x")
    assert s["removed_deleted"] == 1 and db.image_vectors.find_one({"_id": "i05"}) is None


def test_prepare_matches_stored(db):
    from spark.common.vector_search import prepare
    ids, v = [f"i{k:02d}" for k in range(20)], vecs()
    run(db, ids, v, backbone="bb", pv="pv-x")
    stored = np.asarray(db.image_vectors.find_one({"_id": "i07"})["vec"].as_vector().data)
    assert np.allclose(prepare(db, v[7], "bb", "pv-x"), stored, atol=1e-5)


def test_similar_respects_org_filter(db):
    ids = [f"i{k:02d}" for k in range(20)]
    run(db, ids, vecs(), backbone="bb", pv="pv-x")
    top = similar(db, "i00", k=10)
    assert len(top) == 10 and top[0]["_id"] == "i01" and "i00" not in [t["_id"] for t in top]
    assert all(a["score"] >= b["score"] for a, b in zip(top, top[1:]))
    only_b = similar(db, "i00", k=10, org_ids=["org_b"])
    assert len(only_b) == 5 and {t["org_id"] for t in only_b} == {"org_b"}


def test_atlas_drops_the_query_and_rescales():
    from types import SimpleNamespace

    from spark.jobs.vectors_write_back import bson_vec
    calls = []

    def aggregate(p):
        calls.append(p)
        return [{"_id": "q", "score": 1.0}, {"_id": "a", "org_id": "o", "score": 0.95}, {"_id": "b", "org_id": "o", "score": 0.5}]
    coll = SimpleNamespace(find_one=lambda f: {"_id": "q", "backbone_version": "bb", "vec": bson_vec([1.0, 0.0])}, aggregate=aggregate)
    top = similar(SimpleNamespace(image_vectors=coll), "q", k=2, org_ids=["o"], status="ingested", atlas=True)
    assert [(t["_id"], round(t["score"], 6)) for t in top] == [("a", 0.9), ("b", 0.0)]
    vs = calls[0][0]["$vectorSearch"]
    assert vs["limit"] == 3 and vs["queryVector"] == [1.0, 0.0] and vs["filter"]["org_id"] == {"$in": ["o"]}


def test_matrix_rejects_other_types():
    from bson.binary import Binary, BinaryVectorDtype

    from spark.common.vector_search import matrix
    with pytest.raises(ValueError):
        matrix([Binary.from_vector([1, 2], BinaryVectorDtype.INT8)])


def test_atlas_pipeline_shape():
    p = pipeline([0.0] * 512, k=10, org_ids=["org_a"], status="ingested", backbone="bb")
    vs = p[0]["$vectorSearch"]
    assert vs["limit"] == 10 and vs["filter"] == {"org_id": {"$in": ["org_a"]}, "status": "ingested", "backbone_version": "bb"}
    assert vs["index"] == "image_vectors_vec" and len(vs["queryVector"]) == 512
