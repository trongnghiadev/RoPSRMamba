"""Tìm ca tương tự (đề tài §6.15.4). Trên Atlas: `$vectorSearch` với index tools/atlas/image_vectors.vector_index.json.
MongoDB cục bộ (docker compose) không có `$vectorSearch`, nên `similar()` tính chính xác bằng numpy trên cùng
document `image_vectors` và cùng bộ lọc: đây cũng là phương án dự phòng khi M0 không đủ (§6.15.4). `atlas=True` thì dùng index.
"""
import numpy as np
from bson.binary import BinaryVectorDtype

FLOAT32 = BinaryVectorDtype.FLOAT32.value + b"\x00"       # 2 byte đầu của BSON vector: kiểu số, số bit đệm


def matrix(vecs):
    """Danh sách BSON vector float32 → ma trận. Đọc thẳng byte: nhanh hơn as_vector() nhiều lần."""
    raw = [bytes(v) for v in vecs]
    if any(r[:2] != FLOAT32 for r in raw):
        raise ValueError("vec không phải BSON vector float32")
    return np.frombuffer(b"".join(r[2:] for r in raw), "<f4").reshape(len(raw), -1)


def prepare(db, vec, backbone, pv):
    """Embedding thô của một ảnh mới → vector tìm kiếm: trừ vector trung bình của không gian (`vector_spaces`, do
    spark/jobs/vectors_write_back.py ghi) rồi chuẩn hóa L2, như các vector đã lưu."""
    sp = db.vector_spaces.find_one({"_id": f"{backbone}:{pv}"})
    if sp is None:
        raise KeyError(f"chưa có vector_spaces {backbone}:{pv}")
    v = np.asarray(vec, np.float32) - np.asarray(sp["mean"].as_vector().data, np.float32)
    return v / max(float(np.linalg.norm(v)), 1e-12)


def pipeline(query_vec, k=10, org_ids=None, status=None, backbone=None, candidates=200):
    """Pipeline Atlas `$vectorSearch` tương đương similar() (lọc quyền ngay trong truy vấn). `query_vec` phải là vector
    đã chuẩn bị (lấy từ image_vectors, hoặc prepare() cho ảnh mới)."""
    f = {}
    if org_ids is not None:
        f["org_id"] = {"$in": list(org_ids)}
    if status is not None:
        f["status"] = status
    if backbone is not None:
        f["backbone_version"] = backbone
    stage = {"index": "image_vectors_vec", "path": "vec", "queryVector": [float(x) for x in query_vec],
             "numCandidates": min(max(candidates, 10 * k), 10000), "limit": k}
    if f:
        stage["filter"] = f
    return [{"$vectorSearch": stage},
            {"$project": {"vec": 0, "score": {"$meta": "vectorSearchScore"}}}]


def similar(db, image_id, k=10, org_ids=None, status=None, atlas=False):
    """k ảnh gần nhất (tích vô hướng của vector đã chuẩn hóa), không kể chính nó; chỉ trong org_ids được phép."""
    q = db.image_vectors.find_one({"_id": image_id})
    if q is None:
        raise KeyError(image_id)
    keep = ("_id", "org_id", "source", "label", "dup_group")
    if atlas:                                             # index trả cả chính ảnh hỏi; điểm dotProduct của Atlas là (1 + cosine) / 2
        hits = db.image_vectors.aggregate(pipeline(matrix([q["vec"]])[0], k + 1, org_ids, status, q["backbone_version"]))
        return [{**{x: h.get(x) for x in keep}, "score": 2 * h["score"] - 1} for h in hits if h["_id"] != image_id][:k]
    f = {"_id": {"$ne": image_id}, "backbone_version": q["backbone_version"]}
    if org_ids is not None:
        f["org_id"] = {"$in": list(org_ids)}
    if status is not None:
        f["status"] = status
    docs = list(db.image_vectors.find(f, {"vec": 1, "org_id": 1, "source": 1, "label": 1, "dup_group": 1}))
    if not docs:
        return []
    s = matrix([d["vec"] for d in docs]) @ matrix([q["vec"]])[0]
    top = np.argsort(-s, kind="stable")[:k]
    return [{**{x: docs[i].get(x) for x in keep}, "score": float(s[i])}
            for i in top]
