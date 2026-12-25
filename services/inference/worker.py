"""Xử lý tin SQS {job_id, image_id, model_version}: suy luận, ghi `predictions`, cập nhật `jobs` (đề tài §6.8). Tin có thêm
`task: "gradcam"` thì tính Grad-CAM cho dự đoán đã có.

SQS có thể giao một tin nhiều lần, nên mọi bước lặp lại được:
- `predictions` upsert theo (image_id, model_version); đã có dự đoán của đúng tệp mô hình thì dùng lại, không suy luận nữa;
- `jobs.results` mỗi ảnh một phần tử, tiến độ và trạng thái tính lại từ mảng này trong cùng một lệnh cập nhật.
Lỗi do dữ liệu (ảnh hỏng, mô hình không phục vụ được) ghi vào job, không thử lại. Lỗi khác trả tin về hàng đợi; ở lần giao
cuối job ghi thêm `internal_error` để người dùng không chờ mãi, còn tin vẫn vào DLQ.
"""
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from services.inference import live

log = logging.getLogger("inference")
THRESHOLD = 0.5              # tạm: ngưỡng và hiệu chỉnh chốt sau khi đo test
# chỉ cờ về chất lượng ảnh: `images.qc.flags` còn chứa cờ về nhãn, metadata, định dạng tệp
QUALITY_FLAGS = {"too_dark", "fov_not_found"}
PROB_TOL = 1e-4              # xác suất tính lại khi làm Grad-CAM phải khớp dự đoán đã lưu
MAX_RECEIVE = 3              # bằng maxReceiveCount của hàng đợi
STALE = timedelta(minutes=60)  # phải dài hơn MAX_RECEIVE lần visibility timeout của hàng đợi


class Rejected(Exception):
    """Gọi lại cũng vậy."""


def connect():
    """MONGO_URI khi chạy cục bộ; trên Lambda đọc từ SSM (URI Atlas không chứa mật khẩu, xác thực bằng role)."""
    from pymongo import MongoClient
    uri = os.environ.get("MONGO_URI") or _ssm(os.environ["MONGO_URI_PARAM"])
    return MongoClient(uri, serverSelectionTimeoutMS=5000, maxPoolSize=2)[os.environ.get("MONGO_DB", "rop_ops")]


def connect_cache():
    from services.api.app.cache import Cache
    name = os.environ.get("REDIS_URL_PARAM")
    return Cache(os.environ.get("REDIS_URL") or (_ssm(name) if name else ""))


def _ssm(name):
    import boto3
    return boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def now():
    return datetime.now(timezone.utc)


def mark(db, job_id, image_id, error):
    """Ghi kết quả một ảnh vào job. Ảnh đã xong thì không ghi lại nữa, kể cả lỗi đến muộn;
    `timed_out` không thay lý do lỗi đã có. Trả False nếu không có gì để ghi."""
    at = now()
    q = {"_id": job_id, "status": {"$ne": "cancelled"}, "error": {"$ne": "enqueue_failed"}, "image_ids": image_id,
         "results": {"$not": {"$elemMatch": {"image_id": image_id, "error": None}}}}
    if error == "timed_out":
        q["results.image_id"] = {"$ne": image_id}
    done = {"$gte": [{"$size": "$results"}, {"$size": "$image_ids"}]}
    failed = {"$size": {"$filter": {"input": "$results", "cond": {"$ne": ["$$this.error", None]}}}}
    others = {"$filter": {"input": {"$ifNull": ["$results", []]}, "cond": {"$ne": ["$$this.image_id", {"$literal": image_id}]}}}
    return db.jobs.update_one(q, [
        {"$set": {"results": {"$concatArrays": [others, [{"image_id": {"$literal": image_id}, "error": {"$literal": error}}]]}}},
        {"$set": {"progress": {"$divide": [{"$size": "$results"}, {"$size": "$image_ids"}]}, "updated_at": at,
                  "finished_at": {"$cond": [done, at, None]},
                  "error": {"$cond": [{"$gt": [failed, 0]}, {"$concat": [{"$toString": failed}, " ảnh lỗi"]}, None]},
                  "status": {"$cond": [done, {"$cond": [{"$gt": [failed, 0]}, "failed", "succeeded"]}, "running"]}}},
    ]).matched_count == 1


def load(db, msg):
    """(ảnh, mô hình) của tin, ném Rejected nếu không dùng được."""
    image_id, mv = msg["image_id"], msg["model_version"]
    img = db.images.find_one({"_id": image_id}, {"s3.bronze": 1, "org_id": 1, "case_id": 1, "status": 1, "qc.flags": 1})
    if img is None or img["status"] != "ingested":
        raise Rejected("image_not_available")
    model = db.models.find_one({"_id": mv})
    if model is None or model.get("simulated", True) or not model.get("onnx_file"):
        raise Rejected("model_not_servable")
    return img, model


def bronze_key(img):
    return img["s3"]["bronze"].split("/", 3)[3]                   # s3://<bucket>/<key>


def predict(db, msg, infer, drift=None):
    """Trả (kết luận, cờ) của dự đoán, mới tính hoặc đã có."""
    image_id, mv = msg["image_id"], msg["model_version"]
    img, model = load(db, msg)
    key = {"image_id": image_id, "model_version": mv}
    old = db.predictions.find_one({**key, "onnx_sha256": model["onnx_sha256"]}, {"pred": 1, "flags": 1})
    if old:
        return old["pred"], old.get("flags") or []
    out = infer({"image_key": bronze_key(img), "models": [{"id": mv, "onnx_sha256": model["onnx_sha256"]}]})
    if out.get("error"):
        raise Rejected(out["error"])
    p = out["models"][0]["prob"]
    flags = sorted({*out["flags"], *(img.get("qc") or {}).get("flags", [])} & QUALITY_FLAGS)
    # đếm trước khi ghi: ghi lỗi thì tin được giao lại, Redis đã nhớ ảnh nên không đếm hai lần
    shifted = None
    try:
        shifted = drift and drift.observe(img["org_id"], image_id, out.get("qc"))
    except Exception:                                              # theo dõi hỏng không được chặn dự đoán
        log.exception("không theo dõi được drift của ảnh %s", image_id)
    if shifted:
        flags.append("drift")
    at, pred = now(), "rop" if p >= THRESHOLD else "no_rop"
    db.predictions.update_one(key, {"$set": {
        "job_id": msg["job_id"], "case_id": img.get("case_id"), "org_id": img["org_id"], "data_version": model["data_version"],
        "onnx_sha256": model["onnx_sha256"], "preprocess_version": out["preprocess_version"], "silver_sha256": out["silver_sha256"],
        "probs": {model["model_name"].split(".")[0]: p, "ensemble": p}, "pred": pred,
        "threshold": THRESHOLD, "calibrated": False, "confidence": max(p, 1 - p), "flags": flags, "low_confidence": bool(flags),
        "drift_score": None, "gradcam_key": None, "gradcam": None, "simulated": False, "updated_at": at}, "$setOnInsert": {"created_at": at}}, upsert=True)
    return pred, flags


def gradcam(db, msg, explain, write):
    """Bản đồ nhiệt cho dự đoán đã có, tính bằng đúng tệp mô hình đã tạo ra nó. Luôn là vùng đẩy điểm về phía có ROP."""
    img, model = load(db, msg)
    key = {"image_id": msg["image_id"], "model_version": msg["model_version"], "onnx_sha256": model["onnx_sha256"]}
    pred = db.predictions.find_one(key)
    if pred is None:
        raise Rejected("no_prediction")
    if pred.get("gradcam_key"):
        return
    out = explain({"image_key": bronze_key(img), "model": {"id": msg["model_version"], "onnx_sha256": model["onnx_sha256"]}})
    if out.get("error"):
        raise Rejected(out["error"])
    if out["silver_sha256"] != pred["silver_sha256"] or abs(out["prob"] - pred["probs"]["ensemble"]) > PROB_TOL:
        raise Rejected("prediction_mismatch")
    path = f"outputs/{msg['job_id']}/{msg['image_id']}/gradcam.webp"
    write(path, out["webp"], "image/webp")
    r = db.predictions.update_one({**key, "silver_sha256": out["silver_sha256"]}, {"$set": {
        "gradcam_key": path, "gradcam": {"target": "rop", "layer": out["layer"], "peak": out["peak"], "share": out["share"],
                                              "empty": out["peak"] <= 0},
        "updated_at": now()}})
    if not r.matched_count:                                       # dự đoán vừa bị thay trong lúc tính
        raise Rejected("prediction_mismatch")


def process(db, cache, msg, infer, explain, write, drift=None):
    job = db.jobs.find_one({"_id": msg["job_id"], "image_ids": msg["image_id"], "model_version": msg["model_version"],
                            "task": msg["task"]}, {"status": 1, "error": 1, "org_id": 1, "created_at": 1, "queued_at": 1,
                                                   "results": {"$elemMatch": {"image_id": msg["image_id"]}}})
    if job is None or job["status"] == "cancelled" or job.get("error") == "enqueue_failed":
        return "dropped"
    error, pred, flags, start = None, None, [], time.perf_counter()
    try:
        if msg["task"] == "gradcam":
            gradcam(db, msg, explain, write)
        else:
            pred, flags = predict(db, msg, infer, drift)
    except Rejected as e:
        error = str(e)
    fresh = mark(db, msg["job_id"], msg["image_id"], error)
    # ghi MongoDB trước, rồi xóa key
    cache.delete(f"job:{msg['job_id']}:v1", f"pred:{job.get('org_id')}:{msg['image_id']}:{msg['model_version']}")
    # tin giao lại: ảnh đã xong thì `mark` không ghi, ảnh đã lỗi mà vẫn lỗi thì không đếm thêm
    if fresh and msg["task"] is None and not (error and job.get("results")):
        live.done(cache, job["org_id"], error, pred, flags, job.get("queued_at") or job.get("created_at"), time.perf_counter() - start,
                  watched=job["org_id"] in getattr(drift, "orgs", ()))
    return error or "ok"


def parse(body):
    """Chỉ nhận chuỗi: một dict lọt vào truy vấn sẽ thành toán tử của MongoDB."""
    m = json.loads(body)
    msg = {k: m[k] for k in ("job_id", "image_id", "model_version")}
    if not all(isinstance(v, str) for v in msg.values()):
        raise ValueError("tin sai định dạng")
    msg["task"] = m.get("task")
    if msg["task"] not in (None, "gradcam"):
        raise ValueError("tin sai loại việc")
    return msg


def handle(event, db, cache, infer, explain=None, write=None, drift=None):
    failures, counts = [], {}
    for r in event["Records"]:
        msg = None
        try:
            msg = parse(r["body"])
            res = process(db, cache, msg, infer, explain, write, drift)
        except Exception:
            log.exception("tin %s lỗi, trả lại hàng đợi", r["messageId"])
            res = "retry"
            failures.append({"itemIdentifier": r["messageId"]})
            if msg and int(r.get("attributes", {}).get("ApproximateReceiveCount", 1)) >= MAX_RECEIVE:
                try:
                    had = db.jobs.find_one({"_id": msg["job_id"], "results.image_id": msg["image_id"]}, {"_id": 1})
                    fresh = mark(db, msg["job_id"], msg["image_id"], "internal_error")
                    cache.delete(f"job:{msg['job_id']}:v1")
                    if fresh and msg["task"] is None and not had:
                        live.done(cache, db.jobs.find_one({"_id": msg["job_id"]}, {"org_id": 1})["org_id"], "internal_error")
                except Exception:
                    log.exception("không ghi được lỗi vào job")
        counts[res] = counts.get(res, 0) + 1
    log.info(json.dumps({"counts": counts}))
    return {"batchItemFailures": failures}


def timed_out(_):
    raise Rejected("timed_out")


def sweep(db, cache, limit=30):
    """Đóng các job không tiến triển quá STALE: hàm bị giết ở lần giao cuối, hoặc API chết trước khi gửi hàng đợi.

    Mỗi ảnh chưa có kết quả đi qua `process` với bước suy luận luôn báo `timed_out`, nên ảnh đã có dự đoán vẫn được tính là
    xong. Tin đến muộn sau đó vẫn sửa được job như khi chạy lại từ DLQ.
    """
    q = {"type": "infer", "status": {"$in": ["queued", "running"]}, "updated_at": {"$lt": now() - STALE}, "simulated": {"$ne": True}}
    counts = {}
    for job in list(db.jobs.find(q).sort("updated_at", 1).limit(limit)):
        have = {r["image_id"] for r in job.get("results") or []}
        for image_id in [i for i in job["image_ids"] if i not in have]:
            msg = {"job_id": job["_id"], "image_id": image_id, "model_version": job["model_version"], "task": job.get("task")}
            try:
                res = process(db, cache, msg, timed_out, timed_out, None)
            except Exception:
                log.exception("không đóng được ảnh %s của job %s", image_id, job["_id"])
                res = "error"
                try:                                              # dữ liệu job hỏng thì lượt sau cũng lỗi: đóng luôn để không chặn job khác
                    mark(db, job["_id"], image_id, "timed_out")
                except Exception:
                    log.exception("không ghi được lỗi vào job")   # MongoDB lỗi: lượt sau làm lại
            counts[res] = counts.get(res, 0) + 1
    log.info(json.dumps({"sweep": counts}))
    return counts
