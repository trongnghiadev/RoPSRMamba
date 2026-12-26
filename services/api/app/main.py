"""API cục bộ (đề tài §6.14, đề xuất website §9): kiểm quyền bằng effective_mask, cache Redis, rate limit.

    uvicorn services.api.app.main:app --host 127.0.0.1 --port 8000

Biến môi trường: MONGO_URI, MONGO_DB (mặc định rop_ops), REDIS_URL (bỏ trống = không cache),
RATE_LIMIT_PER_MIN (mặc định 120), API_TOKEN_SECRET, QUEUE_URL (bỏ trống = không nhận yêu cầu suy luận),
BUCKET (bỏ trống = không trả đường dẫn ảnh và Grad-CAM), VECTOR_SEARCH (`atlas` = dùng index Atlas; mặc định `exact`, tính chính xác bằng numpy),
DEV_LOGIN (`1` = mở đăng nhập giả lập cho người dùng mô phỏng; chỉ dùng trên máy),
COGNITO_CLIENT_ID và COGNITO_DOMAIN (có cả hai = đăng nhập bằng Cognito; chạy sau API Gateway, xem `services/api/lambda_handler.py`).
"""
import json
import logging
import os
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from pymongo import MongoClient

from services.api.app import access, auth, explore, lineage, ops, registry, shared_stats, similar, timeline, uploads
from services.api.app.access import BIT, names_of
from services.api.app.cache import Cache
from services.api.app.queue import SqsQueue
from services.api.app.storage import S3Storage
from services.inference import live

log = logging.getLogger("api")
PERM_TTL, JOB_TTL_RUNNING, JOB_TTL_DONE, PRED_TTL, CASES_TTL, MODEL_TTL, DASH_TTL = 900, 10, 3600, 3600, 300, 300, 300
URL_TTL = 300
PREVIEW_PV = "pv-0.1"          # bản xem là ảnh silver, cùng khung với Grad-CAM; phải bằng PREPROCESS_VERSION của J5
UPLOADS_PER_MIN = 30           # mỗi yêu cầu tối đa 20 ảnh
EXACT_SLOTS, EXACT_WAIT = 2, 1.0          # tìm chính xác đọc mọi vector của đơn vị: tối đa 2 lượt cùng lúc, chờ tối đa 1 giây


@dataclass
class User:
    id: str
    org_id: str
    mask: int
    version: int


class PermChange(BaseModel):
    grant_mask: int | None = Field(None, lt=1 << 63)
    deny_mask: int | None = Field(None, lt=1 << 63)


class UserChange(BaseModel):
    perm_version: int               # số thấy ở GET /admin/users
    roles: list[str] | None = None
    grant: list[str] | None = None
    deny: list[str] | None = None
    status: Literal["active", "disabled"] | None = None


class OrgChange(BaseModel):
    version: float                  # số thấy ở GET /admin/orgs
    features: list[str] | None = None
    status: Literal["active", "locked"] | None = None


class Activation(BaseModel):
    registry_version: int           # số thấy ở GET /admin/models


class DevLogin(BaseModel):
    user_id: str


class PredictRequest(BaseModel):
    image_ids: list[str] = Field(min_length=1, max_length=20)


class UploadFile(BaseModel):
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    bytes: int = Field(ge=1, le=uploads.MAX_BYTES)
    content_type: Literal["image/jpeg", "image/png", "image/tiff"]
    eye: Literal["OD", "OS"] | None = None


class UploadRequest(BaseModel):
    files: list[UploadFile] = Field(min_length=1, max_length=20)
    case_id: str | None = None


class UploadPredict(BaseModel):
    upload_ids: list[str] = Field(min_length=1, max_length=20)


def jsonable(doc):
    return json.loads(json.dumps(doc, default=lambda o: o.isoformat() if isinstance(o, datetime) else str(o)))


def create_app(mongo_uri=None, mongo_db=None, redis_url=None, rate_limit=None, queue=None, storage=None, dev_login=None, cognito=None):
    dev_login = os.environ.get("DEV_LOGIN") == "1" if dev_login is None else dev_login
    if dev_login and any(os.environ.get(k) for k in ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV", "ECS_CONTAINER_METADATA_URI_V4")):
        raise RuntimeError("DEV_LOGIN cho vào bằng tên người dùng, chỉ dùng trên máy")
    if cognito is None and os.environ.get("COGNITO_CLIENT_ID") and os.environ.get("COGNITO_DOMAIN"):
        cognito = {"client_id": os.environ["COGNITO_CLIENT_ID"], "domain": os.environ["COGNITO_DOMAIN"]}
    mongo_uri = mongo_uri or os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
    db = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)[mongo_db or os.environ.get("MONGO_DB", "rop_ops")]
    cache = Cache(redis_url if redis_url is not None else os.environ.get("REDIS_URL", ""))
    limit = rate_limit or int(os.environ.get("RATE_LIMIT_PER_MIN", "120"))
    if queue is None and os.environ.get("QUEUE_URL"):
        queue = SqsQueue(os.environ["QUEUE_URL"])
    if storage is None and os.environ.get("BUCKET"):
        storage = S3Storage(os.environ["BUCKET"])
    app = FastAPI(title="ROP API (prototype)", **({"docs_url": None, "redoc_url": None, "openapi_url": None} if cognito else {}))          # trang tài liệu API chỉ mở trên máy
    exact_slots = app.state.exact_slots = threading.BoundedSemaphore(EXACT_SLOTS)
    app.state.db, app.state.cache, app.state.fills = db, cache, 0

    started = datetime.now(timezone.utc).timestamp()

    def locked_orgs():
        return db.organizations.distinct("_id", {"status": "locked"})

    def permissions(uid):
        u = db.users.find_one({"_id": uid}, {"effective_mask": 1, "perm_version": 1, "org_id": 1, "status": 1})
        if not u:
            raise HTTPException(401, "invalid_token")
        shut = u["org_id"] and db.organizations.find_one({"_id": u["org_id"], "status": "locked"}, {"_id": 1})
        return {"mask": int(u["effective_mask"]), "version": u["perm_version"], "org_id": u["org_id"], "status": "locked" if shut else u["status"]}

    def current_user(request: Request, authorization: str = Header(None)):
        """Yêu cầu làm thay đổi dữ liệu thì đọc quyền thẳng từ MongoDB, không qua cache."""
        p = auth.verify(authorization[7:]) if authorization and authorization.startswith("Bearer ") else None
        if not p:
            raise HTTPException(401, "invalid_token")
        key, reading = f"perm:{p['sub']}", request.method == "GET"
        perm = cache.get_json(key) if reading else None
        if perm is None:
            perm = permissions(p["sub"])
            if reading and cache.usable:             # không có Redis thì không ghi gì, nên không cần đọc lại
                cache.set_json(key, perm, PERM_TTL)
                now = permissions(p["sub"])          # quyền bị đổi giữa lúc đọc và lúc ghi cache thì bản vừa ghi đã cũ
                if now != perm:
                    cache.delete(key)
                    perm = now
        if perm["status"] != "active":
            raise HTTPException(401, "org_locked" if perm["status"] == "locked" else "user_disabled")
        if perm["version"] != p["pv"]:
            raise HTTPException(401, "perm_stale")      # quyền đã đổi sau khi cấp token → lấy token mới
        return User(p["sub"], perm["org_id"], perm["mask"], perm["version"])

    def guard(u, route, *names):
        if not cache.allow(u.id, route, limit):
            raise HTTPException(429, "rate_limited")
        need = sum(BIT[n] for n in names)
        if u.mask & need != need:
            raise HTTPException(403, "missing_permission")

    def same_org(u, org):
        if org != u.org_id:
            raise HTTPException(404, "not_found")     # 404, không 403: không lộ việc bản ghi tồn tại ở đơn vị khác

    @app.get("/health")
    def health():
        db.command("ping")
        return {"mongo": "ok", "redis": "ok" if cache._do(lambda r: r.ping(), False) else "unavailable"}

    @app.get("/auth/config")
    def auth_config():
        """Trang đăng nhập hỏi trước khi có phiên: đăng nhập bằng cách nào. Không có gì bí mật ở đây."""
        return {"mode": "cognito", **cognito} if cognito else {"mode": "dev" if dev_login else "off"}

    if cognito:
        @app.post("/auth/token")
        def exchange(request: Request):
            """Đổi ID token của Cognito lấy token của API (15 phút, kèm phiên bản quyền). API Gateway đã kiểm chữ ký, hạn và client; hàm chỉ đọc
            kết quả nó gắn vào sự kiện, thứ mà người gọi không tự gửi được. Tới bằng đường không qua bước kiểm đó thì không có kết quả, và bị từ chối."""
            c = auth.gateway_claims(request.scope.get("aws.event"))
            if not c or c.get("token_use") != "id" or c.get("aud") != cognito["client_id"] or not c.get("cognito:username"):
                raise HTTPException(401, "invalid_token")
            uid = c["cognito:username"]
            if not cache.allow(uid, "login", limit):
                raise HTTPException(429, "rate_limited")
            perm = permissions(uid)
            if perm["status"] != "active":
                raise HTTPException(401, "org_locked" if perm["status"] == "locked" else "user_disabled")
            return {"token": auth.mint(uid, perm["version"]), "user_id": uid, "expires_in": auth.TOKEN_TTL_S}

    if dev_login:
        def on_this_machine(request: Request):
            """Chặn trang web lạ trỏ tên miền về 127.0.0.1. Người trong mạng LAN giả được header này, nên API vẫn phải chỉ nghe ở 127.0.0.1."""
            if request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
                raise HTTPException(404, "not_found")

        @app.get("/dev/users", dependencies=[Depends(on_this_machine)])
        def dev_users():
            """Người dùng mô phỏng để chọn ở trang đăng nhập giả lập."""
            return [{"id": d["_id"], "name": d.get("display_name") or d["_id"], "org_id": d["org_id"], "roles": d.get("roles", []), "permissions": names_of(int(d["effective_mask"]))}
                    for d in db.users.find({"status": "active", "org_id": {"$nin": locked_orgs()}}, {"display_name": 1, "org_id": 1, "roles": 1, "effective_mask": 1}).sort([("org_id", 1), ("_id", 1)])]

        @app.post("/dev/login", dependencies=[Depends(on_this_machine)])
        def dev_token(body: DevLogin):
            d = db.users.find_one({"_id": body.user_id, "status": "active", "org_id": {"$nin": locked_orgs()}}, {"perm_version": 1})
            if d is None:
                raise HTTPException(404, "not_found")
            return {"token": auth.mint(d["_id"], d["perm_version"]), "expires_in": auth.TOKEN_TTL_S}

    @app.get("/me")
    def me(u: User = Depends(current_user)):
        """Quyền hiện tại, để giao diện biết trang nào mở được. Mỗi route vẫn tự kiểm quyền."""
        guard(u, "me")
        return {"id": u.id, "name": access.names_in(db, [u.id]).get(u.id, u.id), "org_id": u.org_id, "permissions": names_of(u.mask)}

    @app.get("/jobs/{job_id}")
    def get_job(job_id: str, u: User = Depends(current_user)):
        guard(u, "jobs", "RESULT_VIEW")
        key = f"job:{job_id}:v1"
        job = cache.get_json(key)
        if job is None:
            doc = db.jobs.find_one({"_id": job_id}, {"image_ids": 0})
            if doc:
                job = jsonable(doc)
                cache.set_json(key, job, JOB_TTL_RUNNING if job["status"] in ("queued", "running") else JOB_TTL_DONE)
        if not job:
            raise HTTPException(404, "not_found")
        same_org(u, job["org_id"])
        return job

    def active_model():
        m = cache.get_json("model:active")
        if m is None:
            m = registry.current(db)[0]
            if m is None:
                raise HTTPException(503, "no_active_model")
            m = m["_id"]
            cache.set_json("model:active", m, MODEL_TTL)
        return m

    def servable_model():
        """Mô hình active, đọc thẳng MongoDB; bản giả lập không suy luận được."""
        m = registry.current(db)[0]
        if m is None:
            raise HTTPException(503, "no_active_model")
        if m.get("simulated", True) or not m.get("onnx_file"):
            raise HTTPException(503, "model_not_servable")
        return m["_id"]

    def submit(u, ids, mv, job_id=None, **task):
        """Tạo job rồi gửi mỗi ảnh một tin."""
        now, job_id = datetime.now(timezone.utc), job_id or f"job_{uuid.uuid4().hex[:16]}"
        db.jobs.insert_one({"_id": job_id, "type": "infer", **task, "org_id": u.org_id, "user_id": u.id, "image_ids": ids, "model_version": mv,
                            "status": "queued", "progress": 0.0, "results": [], "error": None, "simulated": False,
                            "created_at": now, "updated_at": now, "finished_at": None})
        dispatch(job_id, u.org_id, ids, mv, **task)
        return job_id

    def dispatch(job_id, org, ids, mv, **task):
        """Gửi mỗi ảnh một tin cho job đang ở `queued`."""
        try:
            queue.send([{"job_id": job_id, "image_id": i, "model_version": mv, **task} for i in ids])
        except Exception:
            log.exception("không gửi được job %s", job_id)
            # một phần tin có thể đã lọt vào hàng đợi: `enqueue_failed` làm bên nhận bỏ qua chúng; job đã xong hết thì giữ nguyên
            now = datetime.now(timezone.utc)
            r = db.jobs.update_one({"_id": job_id, "status": {"$ne": "succeeded"}},
                                   {"$set": {"status": "failed", "error": "enqueue_failed", "finished_at": now, "updated_at": now}})
            if r.matched_count:
                raise HTTPException(503, "queue_unavailable")
        if not task:
            live.add(cache, org, {"queued": len(ids)})

    @app.post("/predict", status_code=202)
    def predict(body: PredictRequest, u: User = Depends(current_user)):
        """Mô hình chốt ngay lúc này."""
        guard(u, "predict", "RESULT_RERUN")
        if queue is None:
            raise HTTPException(503, "queue_unavailable")
        ids = list(dict.fromkeys(body.image_ids))
        imgs = {d["_id"]: d["status"] for d in db.images.find({"_id": {"$in": ids}, "org_id": u.org_id,
                                                               "status": {"$in": ["ingested", "excluded"]}}, {"status": 1})}
        if len(imgs) != len(ids):
            raise HTTPException(404, "not_found")        # không nói ảnh nào: có thể là ảnh của đơn vị khác
        if "excluded" in imgs.values():
            raise HTTPException(409, "image_excluded")
        mv = servable_model()
        return {"job_id": submit(u, ids, mv), "model_version": mv, "images": len(ids)}

    @app.post("/uploads", status_code=201)
    def start_uploads(body: UploadRequest, u: User = Depends(current_user)):
        """Đường dẫn ghi tạm cho từng ảnh. Trình duyệt PUT đúng tệp đã khai, kèm đủ `headers`."""
        guard(u, "uploads_new", "IMAGE_UPLOAD", *(["CASE_UPDATE"] if body.case_id else []))
        if not cache.allow(u.id, "uploads_links", UPLOADS_PER_MIN):
            raise HTTPException(429, "rate_limited")
        if storage is None:
            raise HTTPException(503, "storage_unavailable")
        if body.case_id and db.cases.find_one({"_id": body.case_id, "org_id": u.org_id}, {"_id": 1}) is None:
            raise HTTPException(404, "case_not_found")
        return {"uploads": uploads.create(db, storage, u, body.files, body.case_id, URL_TTL, uploads.now_utc()), "expires_in": URL_TTL}

    def real_model():
        """Mô hình active nếu suy luận được, để trang tải ảnh nói đúng tình trạng mà không báo lỗi cả trang."""
        try:
            return servable_model()
        except HTTPException:
            return None

    @app.get("/uploads")
    def my_uploads(u: User = Depends(current_user)):
        """Ảnh người gọi tải lên trong 30 ngày. Chỉ nói đã có dự đoán hay chưa, không trả kết quả."""
        guard(u, "uploads", "IMAGE_UPLOAD")
        out = uploads.states(db, u, real_model(), uploads.now_utc())
        see, case = u.mask & BIT["IMAGE_VIEW"], u.mask & BIT["CASE_READ"]
        for x in out:
            del x["job_id"]
            if not case:                                          # ảnh có sẵn mang ca và mắt do người khác ghi
                x["case_code"] = x["eye"] = None
        return [{**x, "thumb": temporary(f"objects/thumbs/{x['image_id']}.webp") if see and x["state"] == "ready" else None} for x in out]

    @app.post("/uploads/predict", status_code=202)
    def predict_uploads(body: UploadPredict, u: User = Depends(current_user)):
        """Dự đoán lần đầu cho ảnh chính người gọi vừa tải. Ảnh đã có dự đoán của mô hình đang dùng thì bỏ qua, nên không cần `RESULT_RERUN`."""
        guard(u, "uploads_predict", "IMAGE_UPLOAD")
        if queue is None:
            raise HTTPException(503, "queue_unavailable")
        mv = servable_model()
        job_id, ids = uploads.claim(db, u, mv, body.upload_ids, uploads.now_utc())
        if ids:
            submit(u, ids, mv, job_id)
        return {"images": len(ids)}

    @app.post("/images/{image_id}/gradcam", status_code=202)
    def request_gradcam(image_id: str, response: Response, u: User = Depends(current_user)):
        """Đã có thì trả 200, đang chạy thì trả lại job đó. Hai yêu cầu cùng lúc có thể tạo hai job; kết quả vẫn đúng."""
        guard(u, "gradcam", "RESULT_VIEW")
        if db.images.find_one({"_id": image_id, "org_id": u.org_id, "status": "ingested"}, {"_id": 1}) is None:
            raise HTTPException(404, "not_found")
        mv = servable_model()
        pred = db.predictions.find_one({"image_id": image_id, "model_version": mv}, {"gradcam_key": 1})
        if pred is None:
            raise HTTPException(404, "no_prediction")
        if pred.get("gradcam_key"):
            response.status_code = 200
            return {"ready": True, "job_id": None, "model_version": mv}
        if queue is None:
            raise HTTPException(503, "queue_unavailable")
        running = db.jobs.find_one({"task": "gradcam", "image_ids": image_id, "model_version": mv, "status": {"$in": ["queued", "running"]},
                                    "created_at": {"$gt": datetime.now(timezone.utc) - timedelta(minutes=10)}}, {"_id": 1})
        return {"ready": False, "job_id": running["_id"] if running else submit(u, [image_id], mv, task="gradcam"), "model_version": mv}

    @app.get("/images/{image_id}/gradcam")
    def get_gradcam(image_id: str, u: User = Depends(current_user)):
        """Đường dẫn tạm tới ảnh phủ bản đồ nhiệt. Đọc thẳng MongoDB, không cache."""
        guard(u, "gradcam", "RESULT_VIEW")
        if db.images.find_one({"_id": image_id, "org_id": u.org_id, "status": "ingested"}, {"_id": 1}) is None:
            raise HTTPException(404, "not_found")
        mv = servable_model()
        pred = db.predictions.find_one({"image_id": image_id, "model_version": mv}, {"gradcam_key": 1, "gradcam": 1})
        if pred is None or not pred.get("gradcam_key"):
            raise HTTPException(404, "no_gradcam")
        if storage is None:
            raise HTTPException(503, "storage_unavailable")
        return {"url": storage.url(pred["gradcam_key"], URL_TTL), "expires_in": URL_TTL, "model_version": mv, **pred["gradcam"]}

    def temporary(key):
        return storage.url(key, URL_TTL) if storage is not None and key else None

    @app.get("/images/{image_id}")
    def get_image(image_id: str, u: User = Depends(current_user)):
        """Thông tin và đường dẫn tạm tới bản xem 512 px. Ảnh gốc cần `IMAGE_DOWNLOAD_ORIGINAL` nên không trả ở đây. `label` là nhãn của bộ dữ liệu."""
        guard(u, "image", "IMAGE_VIEW", "RESULT_VIEW")
        d = db.images.find_one({"_id": image_id, "org_id": u.org_id, "status": "ingested"},
                               {"source": 1, "device": 1, "eye": 1, "width": 1, "height": 1, "case_id": 1, "labels.unified": 1, "qc.flags": 1, "dup_group": 1, "also_seen_at.org_id": 1, "also_seen_at.source": 1})
        if d is None:
            raise HTTPException(404, "not_found")
        label = (d.get("labels") or {}).get("unified") or {}
        d["case_id"] = None if d.get("case_id") == "case_unassigned" else d.get("case_id")
        return {"image_id": image_id, **{k: d.get(k) for k in ("source", "device", "eye", "width", "height", "case_id")},
                "label": {k: label.get(k) for k in ("rop_binary", "rop_stage", "aggressive_rop", "plus_status", "treated")},
                "qc_flags": explore.flags_of_one(db, u.org_id, d),
                "preview": temporary(f"objects/silver/pv={PREVIEW_PV}/{image_id}.png"), "expires_in": URL_TTL}

    @app.get("/images/{image_id}/prediction")
    def get_prediction(image_id: str, u: User = Depends(current_user)):
        guard(u, "prediction", "RESULT_VIEW")
        img = db.images.find_one({"_id": image_id}, {"org_id": 1})
        if not img:
            raise HTTPException(404, "not_found")
        same_org(u, img["org_id"])
        mv = active_model()
        key = f"pred:{u.org_id}:{image_id}:{mv}"
        pred = cache.get_json(key)
        if pred is None:
            doc = db.predictions.find_one({"image_id": image_id, "model_version": mv})
            if not doc:
                raise HTTPException(404, "no_prediction")
            pred = jsonable(doc)
            cache.set_json(key, pred, PRED_TTL)
        return pred

    @app.get("/images/{image_id}/lineage")
    def get_lineage(image_id: str, model_version: str | None = None, u: User = Depends(current_user)):
        """Mặc định là dự đoán của mô hình đang dùng; `model_version` để xem dự đoán của mô hình cũ."""
        guard(u, "lineage", "RESULT_VIEW")
        img = db.images.find_one({"_id": image_id, "org_id": u.org_id, "status": {"$ne": "deleted"}},
                                 {"source": 1, "ingested_at": 1, "split": 1, "split_version": 1, "labels.unified.mapping_version": 1})
        if img is None:
            raise HTTPException(404, "not_found")
        pred = db.predictions.find_one({"image_id": image_id, "model_version": model_version or active_model()})
        if pred is None:
            raise HTTPException(404, "no_prediction")
        return jsonable(lineage.trace(db, img, pred))

    @app.get("/images/{image_id}/similar")
    def similar_images(image_id: str, k: int = Query(10, ge=1, le=50), include_same_patient: bool = False, u: User = Depends(current_user)):
        """Ảnh giống nhất trong đơn vị của người gọi. `label` là nhãn của bộ dữ liệu, không phải dự đoán."""
        guard(u, "similar", "IMAGE_VIEW", "RESULT_VIEW")
        img = db.images.find_one({"_id": image_id, "org_id": u.org_id, "status": {"$ne": "deleted"}}, {"org_id": 1, "patient_key": 1, "dup_group": 1})
        if img is None:
            raise HTTPException(404, "not_found")
        q = db.image_vectors.find_one({"_id": image_id}, {"backbone_version": 1, "simulated": 1})
        if q is None:
            raise HTTPException(404, "no_vector")
        if os.environ.get("VECTOR_SEARCH", "exact") == "atlas":
            found = similar.search(db, img, k, include_same_patient, atlas=True)
        elif not exact_slots.acquire(timeout=EXACT_WAIT):
            raise HTTPException(503, "search_busy")
        else:
            try:
                found = similar.search(db, img, k, include_same_patient, atlas=False)
            finally:
                exact_slots.release()
        for x in found:
            x["thumb"] = temporary(f"objects/thumbs/{x['image_id']}.webp")
        return {"image_id": image_id, "backbone_version": q["backbone_version"], "simulated": q.get("simulated", True), "results": found}

    @app.get("/cases/{case_id}/timeline")
    def get_timeline(case_id: str, u: User = Depends(current_user)):
        """Mọi lượt khám của bệnh nhân có ca này, trong đơn vị của người gọi. Chưa có mô hình đang dùng thì vẫn trả nhãn."""
        guard(u, "timeline", "CASE_READ", "RESULT_VIEW", "COMPARE_VIEW")
        case = db.cases.find_one({"_id": case_id, "org_id": u.org_id})
        if case is None:
            raise HTTPException(404, "not_found")
        model = registry.current(db)[0]
        return jsonable(timeline.build(db, case, model and model["_id"]))

    @app.get("/orgs/{org}/cases")
    def list_cases(org: str, u: User = Depends(current_user)):
        guard(u, "cases", "CASE_READ")
        same_org(u, org)
        key = f"cases:{org}:p1:v{cache.version(f'cases_ver:{org}')}"
        page = cache.get_json(key)
        if page is None:
            page = jsonable(list(db.cases.find({"org_id": org}, {"case_code": 1, "exam_date": 1, "n_images": 1, "has_rop": 1,
                                                                  "max_stage": 1, "device": 1})
                                 .sort([("exam_date", -1), ("_id", 1)]).limit(20)))
            cache.set_json(key, page, CASES_TTL)
        return page

    @app.get("/orgs/{org}/patients")
    def list_patients(org: str, min_visits: int = Query(2, ge=1, le=50), limit: int = Query(50, ge=1, le=200), u: User = Depends(current_user)):
        """Bệnh nhân có từ `min_visits` lượt khám, nhiều lượt trước. `case_id` là một ca bất kỳ của người đó, để mở dòng thời gian."""
        guard(u, "patients", "CASE_READ")
        same_org(u, org)
        return list(db.cases.aggregate([
            {"$match": {"org_id": org, "patient_key": {"$ne": None}}},
            {"$group": {"_id": "$patient_key", "case_id": {"$min": "$_id"}, "visits": {"$sum": 1}, "ga_weeks": {"$first": "$ga_weeks"}}},
            {"$match": {"visits": {"$gte": min_visits}}}, {"$sort": {"visits": -1, "case_id": 1}}, {"$limit": limit}, {"$project": {"_id": 0}}]))

    @app.get("/orgs/{org}/images")
    def list_images(org: str, status: Literal["ingested", "excluded"] = "ingested", label: Literal[tuple(explore.LABELS)] | None = None,
                    split: Literal[(*explore.SPLITS, "none")] | None = None, dup: Literal["near", "exact"] | None = None,
                    flag: str | None = Query(None, max_length=60), device: str | None = Query(None, max_length=100), source: str | None = Query(None, max_length=60),
                    page: int = Query(0, ge=0, le=1000), u: User = Depends(current_user)):
        """Ảnh của đơn vị theo bộ lọc, kèm số ảnh của từng lựa chọn. `none` là "không có": không có cờ, không thuộc tập nào, không ghi máy chụp."""
        guard(u, "explore", "IMAGE_VIEW", "RESULT_VIEW")
        same_org(u, org)
        chosen = {"status": status, "label": label, "split": split, "dup": dup, "flag": flag or None, "device": device or None, "source": source or None}
        return explore.images(db, org, chosen, page, lambda i: temporary(f"objects/thumbs/{i}.webp"))

    @app.get("/orgs/{org}/images/summary")
    def images_summary(org: str, u: User = Depends(current_user)):
        """Chỉ các số đếm, cho trang chính: không mở ảnh nào."""
        guard(u, "explore", "IMAGE_VIEW", "RESULT_VIEW")
        same_org(u, org)
        return explore.summary(db, explore.own_of(db, org))

    @app.get("/orgs/{org}/duplicates")
    def list_duplicates(org: str, page: int = Query(0, ge=0, le=1000), u: User = Depends(current_user)):
        """Các nhóm ảnh gần như trùng trong đơn vị và điều không khớp trong mỗi nhóm."""
        guard(u, "explore", "IMAGE_VIEW", "RESULT_VIEW")
        same_org(u, org)
        return explore.duplicates(db, org, page, lambda i: temporary(f"objects/thumbs/{i}.webp"))

    @app.get("/orgs/{org}/dashboard")
    def dashboard(org: str, u: User = Depends(current_user)):
        guard(u, "dashboard", "ORG_STATS_VIEW")
        same_org(u, org)

        def compute():
            app.state.fills += 1
            st = {d["_id"]: d["n"] for d in db.images.aggregate([{"$match": {"org_id": org}}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
            js = {d["_id"]: d["n"] for d in db.jobs.aggregate([{"$match": {"org_id": org}}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
            return {"cases": db.cases.count_documents({"org_id": org}), "cases_with_rop": db.cases.count_documents({"org_id": org, "has_rop": True}),
                    "images_by_status": st, "jobs_by_status": js}
        data, how = cache.get_or_fill(f"dash:org_summary:{org}", DASH_TTL, compute)
        return {"data": data, "cache": how}

    @app.get("/orgs/{org}/live")
    def live_counters(org: str, minutes: int = Query(15, ge=1, le=live.WINDOW), u: User = Depends(current_user)):
        """Số đếm theo phút từ Redis. Redis lỗi thì báo lỗi, không trả số 0."""
        guard(u, "live", "ORG_STATS_VIEW")
        same_org(u, org)
        data = live.read(cache, org, minutes)
        if data is None:
            raise HTTPException(503, "live_unavailable")
        return data

    @app.get("/orgs/{org}/drift")
    def drift_windows(org: str, u: User = Depends(current_user)):
        """Các cửa sổ drift đã đóng và cửa sổ đang gom, từ Redis. Redis lỗi thì báo lỗi, không trả "không lệch"."""
        guard(u, "drift", "ORG_STATS_VIEW")
        same_org(u, org)
        data = live.drift(cache, org)
        if data is None:
            raise HTTPException(503, "live_unavailable")
        return data

    @app.get("/stats/shared")
    def shared_tables(u: User = Depends(current_user)):
        """Các bảng có thể hỏi, giá ε của từng bảng và ngân sách còn lại trong tháng."""
        guard(u, "shared", "CROSS_ORG_AGGREGATE")
        return {"epsilon_remaining": shared_stats.remaining(db, u.id, datetime.now(timezone.utc)), "epsilon_budget": shared_stats.BUDGET,
                "templates": [{"id": k, "title": t["title"], "epsilon": t["epsilon"], "needs_year": t["year"], "note": t.get("note")} for k, t in shared_stats.TEMPLATES.items()]}

    @app.post("/stats/shared/{template}")
    def shared_table(template: str, year: int | None = None, u: User = Depends(current_user)):
        """Bảng gộp nhiều đơn vị, có nhiễu. Lần đầu trong tháng trừ ε của người gọi, hỏi lại thì không."""
        guard(u, "shared", "CROSS_ORG_AGGREGATE")
        now = datetime.now(timezone.utc)
        with cache.lock(f"eps:{u.id}", 60000) as free:
            if not free:
                raise HTTPException(409, "query_in_progress")
            try:
                doc, charged = shared_stats.request(db, u, template, year, now)
            except shared_stats.Refused as e:
                raise HTTPException(e.code, e.reason)
        return {**jsonable({k: v for k, v in doc.items() if k != "_id"}), "charged": charged,
                "epsilon_remaining": shared_stats.remaining(db, u.id, now)}

    @app.post("/orgs/{org}/users/{uid}/permissions")
    def change_permissions(org: str, uid: str, body: PermChange, u: User = Depends(current_user)):
        guard(u, "permissions", "ORG_USER_MANAGE")
        same_org(u, org)
        try:
            eff, version = access.change_user(db, u, {"org_id": org}, uid, datetime.now(timezone.utc), grant=body.grant_mask, deny=body.deny_mask)
        except registry.Refused as e:
            raise HTTPException(e.code, e.reason)
        cache.delete(f"perm:{uid}")   # ghi MongoDB trước, rồi xóa key (không cập nhật key)
        return {"user_id": uid, "effective_mask_hex": "0x%X" % eff, "perm_version": version}

    @app.get("/admin/models")
    def list_models(u: User = Depends(current_user)):
        guard(u, "models", "MODEL_MANAGE")
        active, version = registry.current(db)
        models = list(db.models.find().sort([("created_at", -1), ("_id", 1)]))
        return {"registry_version": version, "active": active and active["_id"], "models": jsonable(models),
                "names": access.names_in(db, [m.get(k) for m in models for k in ("uploaded_by", "activated_by")])}

    @app.post("/admin/models/{model_id}/activate")
    def activate_model(model_id: str, body: Activation, u: User = Depends(current_user)):
        guard(u, "activate", "MODEL_ACTIVATE")
        with cache.lock("model:activate", 30000) as free:
            if not free:
                raise HTTPException(409, "activation_in_progress")
            try:
                version = registry.activate(db, model_id, u.id, body.registry_version, datetime.now(timezone.utc))
            except registry.Refused as e:
                raise HTTPException(e.code, e.reason)
            cache.delete("model:active")
        return {"active": model_id, "registry_version": version}

    # ---------- quản trị

    def scope(u, route, own, every):
        """Bộ lọc theo đơn vị: {} khi có quyền trên mọi đơn vị, chỉ đơn vị của mình khi có quyền trong đơn vị."""
        guard(u, route)
        if u.mask & BIT[every]:
            return {}
        if u.mask & BIT[own] and u.org_id:
            return {"org_id": u.org_id}
        raise HTTPException(403, "missing_permission")

    @contextmanager
    def refusals():
        try:
            yield
        except registry.Refused as e:
            raise HTTPException(e.code, e.reason)

    @app.get("/admin/system")
    def admin_system(u: User = Depends(current_user)):
        guard(u, "admin", "SYSTEM_STATS_VIEW")
        return ops.system(db, cache, queue, storage, limit, started)

    @app.get("/admin/data")
    def admin_data(u: User = Depends(current_user)):
        guard(u, "admin", "SYSTEM_STATS_VIEW")
        return ops.data(db)

    @app.get("/admin/pipeline")
    def admin_pipeline(u: User = Depends(current_user)):
        guard(u, "admin", "SYSTEM_STATS_VIEW")
        return ops.pipeline(db)

    @app.get("/admin/jobs")
    def admin_jobs(days: int = Query(30, ge=1, le=90), org: str | None = None, status: Literal["queued", "running", "succeeded", "failed", "cancelled"] | None = None,
                   u: User = Depends(current_user)):
        guard(u, "admin", "JOB_ADMIN")
        return ops.jobs(db, datetime.now(timezone.utc), days, org, status)

    @app.post("/admin/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, u: User = Depends(current_user)):
        guard(u, "admin_write", "JOB_ADMIN")
        with refusals():
            job, left = ops.cancel(db, u, job_id, datetime.now(timezone.utc))
        cache.delete(f"job:{job_id}:v1")
        if not job.get("task"):
            live.add(cache, job.get("org_id"), {"dropped": left})          # các ảnh này sẽ không bao giờ có kết quả
        return {"id": job_id, "status": "cancelled"}

    @app.post("/admin/jobs/{job_id}/retry", status_code=202)
    def retry_job(job_id: str, u: User = Depends(current_user)):
        guard(u, "admin_write", "JOB_ADMIN")
        if queue is None:
            raise HTTPException(503, "queue_unavailable")
        with refusals():
            job, ids = ops.reopen(db, u, job_id, datetime.now(timezone.utc))
        cache.delete(f"job:{job_id}:v1")
        dispatch(job_id, job.get("org_id"), ids, job["model_version"], **({"task": job["task"]} if job.get("task") else {}))
        return {"id": job_id, "status": "queued", "images": len(ids)}

    @app.get("/admin/users")
    def admin_users(u: User = Depends(current_user)):
        return access.users(db, u, scope(u, "admin", "ORG_USER_MANAGE", "ORG_MANAGE"))

    @app.patch("/admin/users/{uid}")
    def admin_change_user(uid: str, body: UserChange, u: User = Depends(current_user)):
        where = scope(u, "admin_write", "ORG_USER_MANAGE", "ORG_MANAGE")
        with refusals():
            grant, deny = (None if x is None else access.mask_of(x) for x in (body.grant, body.deny))
            _, version = access.change_user(db, u, where, uid, datetime.now(timezone.utc), body.perm_version, body.roles, grant, deny, body.status)
        cache.delete(f"perm:{uid}")
        return {"id": uid, "perm_version": version}

    @app.get("/admin/orgs")
    def admin_orgs(u: User = Depends(current_user)):
        guard(u, "admin", "ORG_MANAGE")
        return access.orgs(db)

    @app.patch("/admin/orgs/{org}")
    def admin_change_org(org: str, body: OrgChange, u: User = Depends(current_user)):
        guard(u, "admin_write", "ORG_MANAGE")
        with refusals():
            ids = access.change_org(db, u, org, datetime.now(timezone.utc), body.version, None if body.features is None else access.mask_of(body.features), body.status)
        if ids:
            cache.delete(*(f"perm:{i}" for i in ids))
        return {"id": org, "users": len(ids)}

    @app.get("/admin/security")
    def admin_security(u: User = Depends(current_user)):
        guard(u, "admin", "AUDIT_VIEW_ALL")
        return access.security(db, bool(cache._do(lambda r: r.ping(), False)), dev_login, datetime.now(timezone.utc))

    @app.get("/admin/audit")
    def admin_audit(page: int = Query(0, ge=0, le=1000), action: str | None = None, org: str | None = None, who: str | None = Query(None, max_length=80, pattern="^[^\\x00]*$"),
                    u: User = Depends(current_user)):
        return access.audit(db, scope(u, "admin", "AUDIT_VIEW_ORG", "AUDIT_VIEW_ALL"), page, action, org, who)

    return app


app = create_app() if os.environ.get("ROP_API_AUTOSTART", "1") == "1" else None
