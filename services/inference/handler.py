"""Lambda suy luận (đề tài §6.8). Tin từ SQS do worker.py xử lý; {"task": "sweep"} (gọi theo lịch) đóng các job
bị kẹt; gọi trực tiếp thì nhận một ảnh bronze + danh sách mô hình và trả
logit, xác suất của từng mô hình.

Gọi trực tiếp: {"image_key": "objects/bronze/<sha256>.<jpg|png|tif>", "models": [{"id": "<tên>:<phiên bản>", "onnx_sha256": "…"}]}

- Tiền xử lý dùng đúng mã của J5 (spark/preprocess/transform.py), nên ảnh vào mô hình giống ảnh lúc huấn luyện.
- Xác suất chưa hiệu chỉnh và chưa kết hợp.
- `silver_sha256` là SHA256 của ảnh sau tiền xử lý, so được với `silver.image_preprocess`.
- Ảnh không giải mã hoặc tiền xử lý được trả về `error`, gọi lại cũng vậy. Yêu cầu sai, lỗi S3 hoặc mô hình sai SHA256 thì ném lỗi.
"""
import hashlib
import json
import logging
import math
import os
import re
import time

import cv2
import numpy as np

from services.inference import drift, worker
from services.inference.gradcam import overlay
from services.inference.models import DirStore, Models, S3Store
from spark.preprocess.transform import PREPROCESS_VERSION, preprocess
from spark.qc.measure import measure

log = logging.getLogger("inference")
log.setLevel(logging.INFO)

IMAGE_KEY = re.compile(r"objects/bronze/[0-9a-f]{64}\.(jpg|png|tif)")
_models = _db = _cache = _drift = None
_drift_retry = 0.0
_cold = True


def runtime():
    global _models
    if _models is None:
        store = DirStore(os.environ["LAKE_DIR"]) if "LAKE_DIR" in os.environ else S3Store(os.environ["BUCKET"])
        _models = Models(store, PREPROCESS_VERSION)
    return _models


def notifier():
    """Gửi SNS tới ALERT_TOPIC_ARN; không đặt thì chỉ ghi log. Chờ ngắn và không thử lại: SNS treo không được giữ lượt suy luận."""
    arn = os.environ.get("ALERT_TOPIC_ARN")
    if not arn:
        return None

    def publish(subject, text):                                    # tạo client ở đây: lỗi cấu hình AWS không được tắt theo dõi drift
        import boto3
        from botocore.config import Config
        sns = boto3.client("sns", config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}))
        sns.publish(TopicArn=arn, Subject=subject[:100], Message=text)
    return publish


def monitor(cache, read):
    """Bộ theo dõi drift theo mốc ở DRIFT_BASELINE (key trong bucket); không đặt thì tắt. Không nạp được thì chạy tiếp không theo dõi, năm phút sau thử lại."""
    key = os.environ.get("DRIFT_BASELINE")
    if not key:
        return None
    try:
        return drift.Monitor(cache, json.loads(read(key)), notifier())
    except Exception:
        log.exception("không nạp được mốc drift %s, tạm không theo dõi drift", key)
        return None


def sigmoid(z):
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def tensor(png):
    """PNG silver → uint8 1×3×H×W, RGB."""
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None]


def check_key(key):
    if not IMAGE_KEY.fullmatch(key):
        raise ValueError(f"image_key không hợp lệ: {key}")


def silver(data):
    """Tiền xử lý như J5; ảnh không xử lý được thì `png` là None và cờ đầu tiên là lý do."""
    try:
        return preprocess(data)
    except cv2.error as e:
        if getattr(e, "code", None) == cv2.Error.StsNoMem:         # thiếu bộ nhớ là lỗi tạm thời, không phải lỗi của ảnh
            raise
        return {"png": None, "crop": None, "flags": ["preprocess_failed"]}


def explain(event, models):
    """Grad-CAM của một mô hình trên một ảnh: xác suất, ảnh phủ bản đồ nhiệt, giá trị lớn nhất và tỉ phần của bản đồ."""
    check_key(event["image_key"])
    cam = models.cam(event["model"]["id"], event["model"]["onnx_sha256"])
    pre = silver(models.store.read(event["image_key"]))
    if pre["png"] is None:
        return {"error": pre["flags"][0]}
    z, heat, share = cam(tensor(pre["png"]))
    if not (math.isfinite(z) and np.isfinite(heat).all()):
        raise ValueError(f"{event['model']['id']}: logit {z} hoặc bản đồ không hữu hạn")
    return {"prob": sigmoid(z), "silver_sha256": hashlib.sha256(pre["png"]).hexdigest(), "layer": cam.layer, "peak": float(heat.max()), "share": share,
            "webp": overlay(pre["png"], heat, share)}


def infer(event, models):
    key, wanted = event["image_key"], [(m["id"], m["onnx_sha256"]) for m in event["models"]]
    check_key(key)
    if not wanted or len({i for i, _ in wanted}) != len(wanted):
        raise ValueError("danh sách mô hình trống hoặc trùng")
    ms, t = {}, time.perf_counter()

    def lap(name):
        nonlocal t
        now = time.perf_counter()
        ms[name], t = round((now - t) * 1000, 1), now

    sessions = models.load(wanted)
    lap("load_models")
    data = models.store.read(key)
    lap("read_image")
    pre = silver(data)
    out = {"image_key": key, "preprocess_version": PREPROCESS_VERSION, "flags": pre["flags"], "crop": pre["crop"], "ms": ms}
    if pre["png"] is None:
        return {**out, "error": pre["flags"][0], "silver_sha256": None, "models": []}
    out["silver_sha256"] = hashlib.sha256(pre["png"]).hexdigest()
    x = tensor(pre["png"])
    lap("preprocess")
    q = measure(data)                                             # ảnh gốc, cùng cách đo với J3
    out["qc"] = {k: q[k] for k in ("width", "height", "brightness", "blur_lapvar")} if not q["flags"] else None
    lap("qc")
    res = []
    for (model_id, sha), s in zip(wanted, sessions):
        z = float(s.run(["logit"], {"image": x})[0][0])
        if not math.isfinite(z):
            raise ValueError(f"{model_id}: logit {z}")
        res.append({"id": model_id, "onnx_sha256": sha, "logit": z, "prob": sigmoid(z)})
        lap(model_id)
    return {**out, "models": res}


def lambda_handler(event, context):
    global _cold, _db, _cache, _drift, _drift_retry
    if "Records" in event or event.get("task") == "sweep":
        if _db is None:
            _db, _cache = worker.connect(), worker.connect_cache()
        if "Records" not in event:
            return worker.sweep(_db, _cache)
        if _drift is None and time.monotonic() >= _drift_retry:
            _drift, _drift_retry = monitor(_cache, lambda key: runtime().store.read(key)), time.monotonic() + 300
        return worker.handle(event, _db, _cache, lambda e: infer(e, runtime()), lambda e: explain(e, runtime()),
                             lambda *a: runtime().store.write(*a), _drift)
    cold, _cold = _cold, False
    m = runtime()
    before = m.downloads
    out = {**infer(event, m), "cold": cold, "downloads": m.downloads - before}
    log.info(json.dumps({k: out[k] for k in ("image_key", "flags", "ms", "cold", "downloads")}))
    return out
