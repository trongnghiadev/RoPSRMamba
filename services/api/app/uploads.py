"""Ảnh tải từ trang web (đề tài §6.1): API cấp đường dẫn ghi tạm, trình duyệt gửi ảnh thẳng lên kho tệp, hàm ingest xử lý rồi ghi kết quả vào `uploads`.

Trình duyệt khai SHA-256, cỡ và định dạng; ba thứ này cùng đơn vị, ca, mắt nằm trong chữ ký nên không đổi được sau khi API cấp.
`uploads` chỉ để người tải theo dõi, tự xóa sau 30 ngày; ảnh nằm ở `images`. Không nhận tên tệp, vì tên tệp hay có tên bệnh nhân.
"""
import uuid
from datetime import datetime, timedelta, timezone

MAX_BYTES = 25 * 1024 * 1024                  # bằng MAX_BYTES của ingest
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/tiff": "tif"}
PREFIX = "landing/source=upload/"
LOST = timedelta(minutes=15)                  # quá thời gian này mà ingest chưa báo thì coi như ảnh không tới
CLAIM = timedelta(minutes=1)
STUCK = timedelta(minutes=70)                 # dài hơn STALE của bên suy luận (60 phút): tới đây mà job chưa xong thì coi như hỏng
SHOWN = 100                                   # bằng số ảnh trang web cho chọn một lần


def create(db, storage, u, files, case_id, seconds, now):
    """Ghi các ảnh sắp tải rồi trả đường dẫn ghi của từng ảnh, theo đúng thứ tự."""
    docs, out = [], []
    for f in files:
        i = f"up_{uuid.uuid4().hex}"
        key = f"{PREFIX}{u.org_id}/{i}.{EXT[f.content_type]}"
        meta = {"org-id": u.org_id, **({"case-id": case_id} if case_id else {}), **({"eye": f.eye} if f.eye else {})}
        url, headers = storage.put_url(key, seconds, f.bytes, f.content_type, f.sha256, meta)
        docs.append({"_id": i, "org_id": u.org_id, "user_id": u.id, "image_id": f.sha256, "key": key, "bytes": f.bytes, "case_id": case_id, "eye": f.eye,
                     "status": "waiting", "reason": None, "job_id": None, "claimed_at": None, "created_at": now, "updated_at": now})
        out.append({"upload_id": i, "url": url, "headers": headers})
    db.uploads.insert_many(docs)
    return out


def utc(t):
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t


def states(db, u, model, now, only=None):
    """Trạng thái các ảnh người này tải gần đây, mới nhất trước. Tải lại cùng một ảnh thì chỉ tính lần sau cùng, trừ khi lần đó chưa tới nơi mà lần trước đã nhận.
    Trả 100 ảnh mới nhất, cùng các ảnh cũ hơn còn chưa có dự đoán (trong 500 lần tải gần nhất). `job_id` chỉ để `claim` dùng, không trả ra ngoài.

    state: waiting, lost (ingest không báo gì), rejected (kèm reason), ready, excluded, not_added (đã nhận nhưng không nằm trong đơn vị này).
    prediction (chỉ khi ready): done, running, failed, none; unavailable khi không có mô hình thật đang dùng."""
    docs = {}
    for d in db.uploads.find({"user_id": u.id, "org_id": u.org_id}).sort([("created_at", -1), ("_id", 1)]).limit(5 * SHOWN):
        if d["image_id"] not in docs or (docs[d["image_id"]]["status"], d["status"]) == ("waiting", "done"):
            docs[d["image_id"]] = d
    docs = sorted((d for d in docs.values() if only is None or d["_id"] in only), key=lambda d: d["created_at"], reverse=True)
    ids = [d["image_id"] for d in docs]
    images = {d["_id"]: d for d in db.images.find({"_id": {"$in": ids}, "org_id": u.org_id, "status": {"$ne": "deleted"}},
                                                  {"status": 1, "source": 1, "source_path": 1, "case_id": 1, "eye": 1})}
    codes = {d["_id"]: d.get("case_code") for d in db.cases.find({"_id": {"$in": [i.get("case_id") for i in images.values()] + [d["case_id"] for d in docs]},
                                                                  "org_id": u.org_id}, {"case_code": 1})}
    done = {d["image_id"] for d in db.predictions.find({"image_id": {"$in": ids}, "model_version": model}, {"image_id": 1})} if model else set()
    jobs = {d["_id"]: d for d in db.jobs.find({"_id": {"$in": [d["job_id"] for d in docs if d["job_id"]]}}, {"status": 1, "model_version": 1, "results": 1, "updated_at": 1})}

    def predicted(d):
        if d["image_id"] in done:
            return "done"
        if not model:
            return "unavailable"
        if not d["job_id"]:
            return "none"
        job = jobs.get(d["job_id"])
        if job is None:                                           # vừa giữ chỗ mà job chưa ghi, hoặc API chết giữa chừng
            return "running" if now - utc(d["claimed_at"]) < CLAIM else "failed"
        if job["model_version"] != model:                         # mô hình đã đổi: coi như chưa chạy
            return "none"
        errors = {r["image_id"]: r["error"] for r in job.get("results") or []}
        over = job["status"] in ("failed", "cancelled") or now - utc(job["updated_at"]) > STUCK
        return "failed" if errors.get(d["image_id"]) or over and d["image_id"] not in errors else "running"

    out = []
    for d in docs:
        img = images.get(d["image_id"])
        if d["status"] == "waiting":
            state = "waiting" if now - utc(d["created_at"]) < LOST else "lost"
        elif d["status"] == "rejected":
            state = "rejected"
        else:
            state = "not_added" if img is None else "ready" if img["status"] == "ingested" else "excluded"
        shown = img if state in ("ready", "excluded") else d      # ảnh đã có từ trước thì giữ ca và mắt cũ
        out.append({"upload_id": d["_id"], "image_id": d["image_id"], "at": utc(d["created_at"]).timestamp(), "state": state,
                    "reason": d["reason"] if state == "rejected" else None, "eye": shown.get("eye"), "case_code": codes.get(shown.get("case_id")),
                    "existed": state in ("ready", "excluded") and (img.get("source"), img.get("source_path")) != ("upload", d["key"][len(PREFIX):]),
                    "prediction": predicted(d) if state == "ready" else None, "job_id": d["job_id"]})
    return out[:SHOWN] + [x for x in out[SHOWN:] if x["prediction"] in ("none", "failed", "running")]


def claim(db, u, model, upload_ids, now):
    """Giữ chỗ cho các ảnh đã nạp xong mà chưa có dự đoán → (job_id, [image_id]). Hai thẻ cùng gửi thì chỉ một thẻ giữ được."""
    job_id, got = f"job_{uuid.uuid4().hex[:16]}", []
    for s in states(db, u, model, now, set(upload_ids)):
        if s["prediction"] not in ("none", "failed"):
            continue
        # so với đúng job_id lúc xét trạng thái: thẻ khác vừa giữ chỗ thì không khớp nữa
        if db.uploads.update_one({"_id": s["upload_id"], "job_id": s["job_id"]}, {"$set": {"job_id": job_id, "claimed_at": now, "updated_at": now}}).modified_count:
            got.append(s["image_id"])
    return job_id, got


def now_utc():
    return datetime.now(timezone.utc)
