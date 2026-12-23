"""Kích hoạt mô hình theo nguyên tắc hai người (đề tài §6.14.1). Tính đúng do MongoDB giữ: một transaction, điều kiện trên
`registry_version`, và index unique một phần `one_active`. Khóa Redis ở API chỉ để tránh làm trùng.

`registry_version` nằm trên document đang active, mỗi lần kích hoạt tăng 1. Người duyệt gửi lại số đã thấy, nên không ai
kích hoạt dựa trên trạng thái cũ."""
from pymongo.errors import DuplicateKeyError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern


class Refused(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code, self.reason = code, reason


def current(db, session=None):
    """(document đang active hoặc None, registry_version)."""
    m = db.models.find_one({"status": "active"}, session=session)
    return m, int((m or {}).get("registry_version", 0))


def activate(db, model_id, user_id, seen_version, now):
    """Chuyển `model_id` (candidate, hoặc retired khi quay lui) sang active. Trả registry_version mới."""
    def tx(s):
        new = db.models.find_one({"_id": model_id}, session=s)
        if new is None:
            raise Refused(404, "not_found")
        if not new.get("uploaded_by"):
            raise Refused(403, "uploader_unknown")
        if new["uploaded_by"] == user_id:
            raise Refused(403, "same_person")
        old, version = current(db, s)
        if version != seen_version:
            raise Refused(409, "registry_changed")
        if new["status"] == "active":
            raise Refused(409, "already_active")
        if old:
            db.models.update_one({"_id": old["_id"]}, {"$set": {"status": "retired", "updated_at": now}}, session=s)
        db.models.update_one({"_id": model_id}, {"$set": {"status": "active", "activated_by": user_id, "activated_at": now,
                                                          "registry_version": version + 1, "updated_at": now}}, session=s)
        db.audit_logs.insert_one({"org_id": None, "actor_id": user_id, "action": "model.activate", "target": model_id, "at": now,
                                  "before": {"active": old and old["_id"], "registry_version": version},
                                  "after": {"active": model_id, "registry_version": version + 1, "uploaded_by": new["uploaded_by"],
                                            "onnx_sha256": new["onnx_sha256"]}}, session=s)
        return version + 1

    with db.client.start_session() as s:
        try:
            return s.with_transaction(tx, read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"))
        except DuplicateKeyError:
            raise Refused(409, "registry_changed") from None
