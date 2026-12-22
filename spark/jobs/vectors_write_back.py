"""Ghi embedding thật từ `<catalog>.silver.embeddings` vào MongoDB `image_vectors` (đề tài §6.15.4), thay vector giả
lập của seed (`backbone_version` = sim-random-0, `simulated` = true).

- Vector ghi vào Mongo là vector đã trừ vector trung bình của mọi ảnh rồi chuẩn hóa L2 (như J4,
  spark/jobs/j4_dedup.py: chưa trừ thì hai ảnh bất kỳ đã có cosine ~0,93, xếp hạng ca tương tự kém). Vì đã chuẩn hóa,
  index Atlas dùng `dotProduct` (tools/atlas/image_vectors.vector_index.json). Vector trung bình lưu ở collection
  `vector_spaces` (`_id` = backbone:preprocess_version) để ảnh mới được trừ đúng vector đó trước khi tìm.
- `org_id`, `source`, `status`, `dup_group`, nhãn tóm tắt lấy từ `images` tại lúc ghi (nguồn sự thật của trường lọc).
- Chỉ ghi document có vector, backbone hoặc trường lọc đổi; chạy lại lần hai không ghi gì. Ảnh có trong `images`
  mà chưa có embedding thì giữ nguyên document cũ và được báo số lượng. Ảnh đã xóa mềm (`status` = deleted, validator
  của `image_vectors` không nhận) thì xóa vector của nó.
- Vector trung bình đổi theo mọi ảnh, nên thêm embedding mới sẽ ghi lại gần như mọi document.
- `vec` là BSON vector float32 (subtype 9), như seed.
    spark-submit spark/jobs/vectors_write_back.py
"""
import os
import sys
from datetime import datetime, timezone

import numpy as np
from bson.binary import Binary, BinaryVectorDtype
from pymongo import MongoClient, ReplaceOne

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from spark.common.embeddings import EMB_BACKBONE, EMB_PV, centered  # noqa: E402

CATALOG = os.environ.get("ROP_CATALOG", "local")
TABLE = os.environ.get("EMBEDDINGS_TABLE", f"{CATALOG}.silver.embeddings")
FILTER_FIELDS = ("org_id", "source", "status", "dup_group", "label", "backbone_version", "dim")


def bson_vec(v):
    return Binary.from_vector([float(x) for x in v], BinaryVectorDtype.FLOAT32)


def centered_space(vecs):
    """→ (vector trung bình, ma trận đã trừ trung bình và chuẩn hóa L2)."""
    v = np.asarray(vecs, np.float32)
    return v.mean(0), centered(v)


def target_docs(images, ids, mat, backbone, now):
    """images: {_id: document images}. Trả về {_id: document image_vectors mới}."""
    out = {}
    for i, row in zip(ids, mat):
        d = images.get(i)
        if d is None or d.get("status") == "deleted":
            continue
        u = (d.get("labels") or {}).get("unified") or {}
        out[i] = {"_id": i, "org_id": d.get("org_id"), "source": d.get("source"), "status": d.get("status"),
                  "dup_group": d.get("dup_group"), "label": {"rop_binary": u.get("rop_binary"), "rop_stage": u.get("rop_stage")},
                  "backbone_version": backbone, "dim": int(len(row)), "vec": bson_vec(row), "simulated": False,
                  "updated_at": now}
    return out


def changed(old, new):
    if old is None:
        return True
    if any(old.get(k) != new[k] for k in FILTER_FIELDS) or old.get("simulated", False):
        return True
    return bytes(old.get("vec", b"")) != bytes(new["vec"])


def run(db, ids, vecs, backbone=EMB_BACKBONE, pv=EMB_PV, batch=500):
    now = datetime.now(timezone.utc)
    mu, mat = centered_space(vecs)
    images = {d["_id"]: d for d in db.images.find({}, {"org_id": 1, "source": 1, "status": 1, "dup_group": 1,
                                                       "labels.unified.rop_binary": 1, "labels.unified.rop_stage": 1})}
    new = target_docs(images, ids, mat, backbone, now)
    old = {d["_id"]: d for d in db.image_vectors.find({"_id": {"$in": list(new)}})}
    ops = [ReplaceOne({"_id": i}, doc, upsert=True) for i, doc in new.items() if changed(old.get(i), doc)]
    for k in range(0, len(ops), batch):
        db.image_vectors.bulk_write(ops[k:k + batch], ordered=False)
    gone = [i for i, d in images.items() if d.get("status") == "deleted"]
    removed = db.image_vectors.delete_many({"_id": {"$in": gone}}).deleted_count if gone else 0
    space = {"_id": f"{backbone}:{pv}", "backbone_version": backbone, "preprocess_version": pv, "dim": int(mat.shape[1]),
             "n": len(ids), "mean": bson_vec(mu), "normalized": "center_l2", "updated_at": now}
    prev = db.vector_spaces.find_one({"_id": space["_id"]})
    if prev is None or bytes(prev["mean"]) != bytes(space["mean"]) or prev.get("n") != space["n"]:
        db.vector_spaces.replace_one({"_id": space["_id"]}, space, upsert=True)
    return {"written": len(ops), "removed_deleted": removed, "vectors": len(new),
            "no_image_doc": len(set(ids) - set(images)),
            "images_without_vector": len(set(images) - set(new) - set(gone)),
            "still_simulated": db.image_vectors.count_documents({"simulated": True})}


def main():
    from pyspark.sql import SparkSession, functions as F

    from spark.common import mongo
    spark = SparkSession.builder.appName("vectors-write-back").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    e = (spark.table(TABLE).where((F.col("backbone_version") == EMB_BACKBONE) & (F.col("preprocess_version") == EMB_PV))
         .select("image_id", "vec").orderBy("image_id").toPandas())
    spark.stop()
    uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
    with MongoClient(uri) as cl:
        s = run(cl[mongo.DB], list(e.image_id), np.stack(e.vec.values))
    print(f"image_vectors: {s['vectors']} vector {EMB_BACKBONE} {EMB_PV}; ghi {s['written']}; embedding không có ảnh "
          f"trên Mongo {s['no_image_doc']}; ảnh chưa có embedding {s['images_without_vector']}; còn giả lập {s['still_simulated']}")


if __name__ == "__main__":
    main()
