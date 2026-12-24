"""Tìm ảnh tương tự trong đơn vị của người gọi (đề tài §6.15.4).

Vector chỉ dùng để xếp hạng. Đơn vị, trạng thái, nhãn đọc lại từ `images`, vì `image_vectors` là bản chép có thể cũ: ảnh vừa bị
loại, xóa hoặc chuyển đơn vị không được lọt ra. Bỏ ảnh cùng bệnh nhân trừ khi được yêu cầu: một bệnh nhân có tới vài trăm ảnh gần
giống nhau, chúng sẽ chiếm hết danh sách."""
from spark.common.vector_search import similar

SLACK = 50          # số ảnh lấy dư, bù cho ảnh có bản chép cũ bị loại khi đối chiếu
FIELDS = {"source": 1, "device": 1, "case_id": 1, "patient_key": 1, "dup_group": 1,
          "labels.unified.rop_binary": 1, "labels.unified.rop_stage": 1}


def search(db, img, k, include_same_patient, atlas):
    """img: document `images` của ảnh hỏi (đã kiểm quyền). KeyError nếu ảnh chưa có vector."""
    org, patient = img["org_id"], img.get("patient_key")
    skip = 0
    if patient is not None and not include_same_patient:
        skip = db.images.count_documents({"org_id": org, "patient_key": patient})
    near = similar(db, img["_id"], k + skip + SLACK, org_ids=[org], status="ingested", atlas=atlas)
    docs = {d["_id"]: d for d in db.images.find({"_id": {"$in": [n["_id"] for n in near]}, "org_id": org, "status": "ingested"}, FIELDS)}
    out = []
    for n in near:
        d = docs.get(n["_id"])
        if d is None:
            continue
        same = None if patient is None or d.get("patient_key") is None else d["patient_key"] == patient     # None: không biết
        if same and not include_same_patient:
            continue
        label = (d.get("labels") or {}).get("unified") or {}
        out.append({"image_id": d["_id"], "score": round(n["score"], 4), "source": d.get("source"), "device": d.get("device"),
                    "case_id": d.get("case_id"), "label": {x: label.get(x) for x in ("rop_binary", "rop_stage")}, "same_patient": same,
                    "duplicate": img.get("dup_group") is not None and d.get("dup_group") == img["dup_group"]})
    return out[:k]
