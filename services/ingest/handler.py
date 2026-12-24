"""Lambda ingest: S3 landing/ → SQS → hàm này → objects/bronze/, objects/thumbs/ và collection images (đề tài §6.1).

- `_id = sha256(bytes gốc)`: nạp lại cùng ảnh không sinh document mới.
- Ghi S3 trước, MongoDB sau: document không bao giờ trỏ tới object chưa có.
- Lỗi dữ liệu (không phải ảnh, quá lớn, hỏng) bỏ qua và ghi log, không thử lại. Lỗi tạm thời (S3, MongoDB)
  trả về trong batchItemFailures để SQS giao lại; quá 3 lần thì tin vào DLQ.
- Nhãn và ca khám của dữ liệu công khai do J2 điền; ở đây chỉ ghi khung nhãn rỗng.
"""
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

from services.ingest import imaging

log = logging.getLogger("ingest")
log.setLevel(logging.INFO)

PUBLIC = {"ostrava": "CC0/NC", "shenzhen": "CC-BY-4.0", "farfum": "CC-BY-4.0", "hvdropdb": "CC-BY-4.0",
          "rop_vl": "CC-BY-4.0"}
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
CONTENT_TYPE = {"jpeg": "image/jpeg", "png": "image/png", "tiff": "image/tiff"}
# Chỉ nạp ảnh đáy mắt: Ostrava dùng bản không chữ in đè; mask phân đoạn của HVDROPDB là chú thích, không phải ảnh.
ONLY_UNDER = {"ostrava": "images_stack_without_captions/"}
SKIP_PART = "_masks/"

_db = None


def mongo_uri():
    """MONGO_URI khi chạy cục bộ; trên Lambda đọc từ SSM (URI Atlas không chứa mật khẩu, xác thực bằng role)."""
    if "MONGO_URI" in os.environ:
        return os.environ["MONGO_URI"]
    import boto3
    p = boto3.client("ssm").get_parameter(Name=os.environ["MONGO_URI_PARAM"], WithDecryption=True)
    return p["Parameter"]["Value"]


def db():
    global _db
    if _db is None:
        from pymongo import MongoClient
        _db = MongoClient(mongo_uri(), serverSelectionTimeoutMS=5000)[os.environ.get("MONGO_DB", "rop_ops")]
    return _db


def _s3():
    import boto3
    return boto3.client("s3")


def parse_key(key):
    """landing/source=<src>/<đường dẫn> → (src, đường dẫn); None nếu không phải ảnh cần nạp."""
    parts = key.split("/", 2)
    if len(parts) < 3 or parts[0] != "landing" or not parts[1].startswith("source="):
        return None
    src, path = parts[1][len("source="):], parts[2]
    if not path.lower().endswith(IMAGE_EXT) or SKIP_PART in path.lower():
        return None
    if src in ONLY_UNDER and not path.startswith(ONLY_UNDER[src]):
        return None
    return src, path


def owner(src, meta):
    if src in PUBLIC:                          # metadata không đổi được đơn vị của dữ liệu công khai
        return f"org_{src}", PUBLIC[src]
    if src == "upload":
        if "org-id" not in meta:
            raise imaging.BadImage("ảnh tải lên thiếu org-id")
        return meta["org-id"], "upload"
    raise imaging.BadImage(f"nguồn lạ: {src}")


def new_doc(_id, src, path, meta, fmt, w, h, size, uris, now):
    org, lic = owner(src, meta)
    return {
        "_id": _id, "source": src, "source_path": path, "org_id": org,
        "case_id": meta.get("case-id", "case_unassigned"), "eye": meta.get("eye") if meta.get("eye") in ("OD", "OS") else None,
        "width": w, "height": h, "bytes": size, "format": fmt,
        "s3": {**uris, "silver": None},
        "labels": {"raw": {}, "unified": {"rop_binary": None, "rop_stage": None, "aggressive_rop": None,
                                          "plus_status": None, "treated": None, "mapping_version": "none"}},
        "qc": {"flags": []}, "annotations": [], "dup_group": None, "also_seen_at": [],
        "license": lic, "status": "ingested", "exclude_reason": None, "ingested_at": now, "updated_at": now,
    }


def ingest_object(s3, images, bucket, key, now=None):
    """Nạp một object. Trả 'inserted' | 'unchanged' | 'updated' | 'skipped'."""
    parsed = parse_key(key)
    if parsed is None:
        return "skipped"
    src, path = parsed
    obj = s3.get_object(Bucket=bucket, Key=key)
    raw = obj["Body"].read()
    meta = {k.lower(): v for k, v in (obj.get("Metadata") or {}).items()}
    owner(src, meta)                          # kiểm nguồn trước khi ghi gì lên S3
    fmt, w, h = imaging.inspect(raw)
    _id = hashlib.sha256(raw).hexdigest()
    clean = imaging.strip_metadata(raw, fmt)
    bronze = f"objects/bronze/{_id}.{imaging.EXT[fmt]}"
    thumb = f"objects/thumbs/{_id}.webp"
    uris = {"landing": f"s3://{bucket}/{key}", "bronze": f"s3://{bucket}/{bronze}", "thumb": f"s3://{bucket}/{thumb}"}
    now = now or datetime.now(timezone.utc)

    cur = images.find_one({"_id": _id}, {"s3": 1, "source": 1, "source_path": 1, "also_seen_at": 1})
    if cur is None or any((cur.get("s3") or {}).get(k) != uris[k] for k in ("bronze", "thumb")):
        s3.put_object(Bucket=bucket, Key=bronze, Body=clean, ContentType=CONTENT_TYPE[fmt])
        s3.put_object(Bucket=bucket, Key=thumb, Body=imaging.thumbnail(clean), ContentType="image/webp")
    if cur is None:
        doc = new_doc(_id, src, path, meta, fmt, w, h, len(raw), uris, now)
        from pymongo.errors import DuplicateKeyError
        try:
            images.insert_one(doc)
            return "inserted"
        except DuplicateKeyError:            # lần giao song song khác vừa chèn trước
            cur = images.find_one({"_id": _id}, {"s3": 1, "source": 1, "source_path": 1, "also_seen_at": 1})

    sets, add = {}, None
    for k in ("bronze", "thumb"):
        if (cur.get("s3") or {}).get(k) != uris[k]:
            sets[f"s3.{k}"] = uris[k]
    here = (src, path)
    known = {(cur.get("source"), cur.get("source_path"))} | \
        {(x.get("source"), x.get("source_path")) for x in cur.get("also_seen_at") or []}
    if here not in known:
        add = {"source": src, "source_path": path}
        if src == "upload":                   # ghi lại đơn vị đã tải lên, để không mất ảnh khỏi phạm vi của họ
            add.update(org_id=meta["org-id"], case_id=meta.get("case-id", "case_unassigned"))
    if not sets and add is None:
        return "unchanged"
    upd = {"$set": {**sets, "updated_at": now}}
    if add:
        upd["$addToSet"] = {"also_seen_at": add}
    images.update_one({"_id": _id}, upd)
    return "updated"


def records(body):
    """Một tin SQS mang một thông báo S3 (có thể nhiều record); bỏ qua s3:TestEvent."""
    msg = json.loads(body)
    for r in msg.get("Records", []):
        if r.get("eventName", "").startswith("ObjectCreated"):
            yield r["s3"]["bucket"]["name"], unquote_plus(r["s3"]["object"]["key"])


def tell_uploader(images, key, status, reason=None):
    """Ảnh tải từ trang web: ghi kết quả vào `uploads` (API tạo trước, `_id` là tên tệp) để người tải biết. Không có document thì thôi."""
    if key.startswith("landing/source=upload/"):
        images.database.uploads.update_one({"_id": os.path.splitext(os.path.basename(key))[0]},
                                           {"$set": {"status": status, "reason": reason, "updated_at": datetime.now(timezone.utc)}})


def handle(event, s3, images):
    failures, counts = [], {}
    for m in event.get("Records", []):
        try:
            for bucket, key in records(m["body"]):
                try:
                    res = ingest_object(s3, images, bucket, key)
                    tell_uploader(images, key, "done")
                except imaging.BadImage as e:
                    log.warning(json.dumps({"key": key, "rejected": str(e)}, ensure_ascii=False))
                    res = "rejected"
                    tell_uploader(images, key, "rejected", e.code)
                counts[res] = counts.get(res, 0) + 1
        except Exception:
            log.exception("tin %s lỗi, trả lại hàng đợi", m.get("messageId"))
            failures.append({"itemIdentifier": m["messageId"]})
    log.info(json.dumps({"counts": counts, "failed_messages": len(failures)}))
    return {"batchItemFailures": failures}


def lambda_handler(event, context):
    return handle(event, _s3(), db().images)
