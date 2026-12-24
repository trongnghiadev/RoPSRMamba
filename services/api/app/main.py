"""API cục bộ (đề tài §6.14, đề xuất website §9): kiểm quyền bằng effective_mask, cache Redis, rate limit.

    uvicorn services.api.app.main:app --host 127.0.0.1 --port 8000

Biến môi trường: MONGO_URI, MONGO_DB (mặc định rop_ops), REDIS_URL (bỏ trống = không cache),
RATE_LIMIT_PER_MIN (mặc định 120), API_TOKEN_SECRET, QUEUE_URL (bỏ trống = không nhận yêu cầu suy luận),
BUCKET (bỏ trống = không trả đường dẫn ảnh và Grad-CAM), VECTOR_SEARCH (`atlas` = dùng index Atlas; mặc định `exact`, tính chính xác bằng numpy),
DEV_LOGIN (`1` = mở đăng nhập giả lập cho người dùng mô phỏng; chỉ dùng trên máy).
"""
import json
import logging
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from bson.int64 import Int64
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from pymongo import MongoClient

from services.api.app import auth, lineage, registry, shared_stats, similar, timeline, uploads
from services.api.app.cache import Cache
from services.api.app.queue import SqsQueue
from services.api.app.storage import S3Storage
from services.inference import live

log = logging.getLogger("api")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
REG = json.load(open(os.path.join(ROOT, "seed", "permissions.json"), encoding="utf-8"))
BIT = {p["name"]: 1 << p["bit"] for p in REG["permissions"]}
ORG_GRANTABLE = int(REG["org_grantable"], 16)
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


class PermChange(BaseModel):
    grant_mask: int | None = None
    deny_mask: int | None = None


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


def names_of(mask):
    return [n for n, b in BIT.items() if mask & b]


def jsonable(doc):
    return json.loads(json.dumps(doc, default=lambda o: o.isoformat() if isinstance(o, datetime) else str(o)))


def create_app(mongo_uri=None, mongo_db=None, redis_url=None, rate_limit=None, queue=None, storage=None, dev_login=None):
    dev_login = os.environ.get("DEV_LOGIN") == "1" if dev_login is None else dev_login
    if dev_login and any(os.environ.get(k) for k in ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV", "ECS_CONTAINER_METADATA_URI_V4")):
        raise RuntimeError("DEV_LOGIN cho vào bằng tên người dùng, chỉ dùng trên máy")
    mongo_uri = mongo_uri or os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
    db = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)[mongo_db or os.environ.get("MONGO_DB", "rop_ops")]
    cache = Cache(redis_url if redis_url is not None else os.environ.get("REDIS_URL", ""))
    limit = rate_limit or int(os.environ.get("RATE_LIMIT_PER_MIN", "120"))
    if queue is None and os.environ.get("QUEUE_URL"):
        queue = SqsQueue(os.environ["QUEUE_URL"])
    if storage is None and os.environ.get("BUCKET"):
        storage = S3Storage(os.environ["BUCKET"])
    app = FastAPI(title="ROP API (prototype)")
    exact_slots = app.state.exact_slots = threading.BoundedSemaphore(EXACT_SLOTS)
    app.state.db, app.state.cache, app.state.fills = db, cache, 0

    def current_user(authorization: str = Header(None)):
        p = auth.verify(authorization[7:]) if authorization and authorization.startswith("Bearer ") else None
        if not p:
            raise HTTPException(401, "invalid_token")
        perm = cache.get_json(f"perm:{p['sub']}")
        if perm is None:
            u = db.users.find_one({"_id": p["sub"]}, {"effective_mask": 1, "perm_version": 1, "org_id": 1, "status": 1})
            if not u:
                raise HTTPException(401, "invalid_token")
            perm = {"mask": int(u["effective_mask"]), "version": u["perm_version"], "org_id": u["org_id"], "status": u["status"]}
            cache.set_json(f"perm:{p['sub']}", perm, PERM_TTL)
        if perm["status"] != "active":
            raise HTTPException(401, "user_disabled")
        if perm["version"] != p["pv"]:
            raise HTTPException(401, "perm_stale")      # quyền đã đổi sau khi cấp token → lấy token mới
        return User(p["sub"], perm["org_id"], perm["mask"])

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

    if dev_login:
        def on_this_machine(request: Request):
            """Chặn trang web lạ trỏ tên miền về 127.0.0.1. Người trong mạng LAN giả được header này, nên API vẫn phải chỉ nghe ở 127.0.0.1."""
            if request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
                raise HTTPException(404, "not_found")

        @app.get("/dev/users", dependencies=[Depends(on_this_machine)])
        def dev_users():
            """Người dùng mô phỏng để chọn ở trang đăng nhập giả lập."""
            return [{"id": d["_id"], "org_id": d["org_id"], "roles": d.get("roles", []), "permissions": names_of(int(d["effective_mask"]))}
                    for d in db.users.find({"status": "active"}, {"org_id": 1, "roles": 1, "effective_mask": 1}).sort([("org_id", 1), ("_id", 1)])]

        @app.post("/dev/login", dependencies=[Depends(on_this_machine)])
        def dev_token(body: DevLogin):
            d = db.users.find_one({"_id": body.user_id, "status": "active"}, {"perm_version": 1})
            if d is None:
                raise HTTPException(404, "not_found")
            return {"token": auth.mint(d["_id"], d["perm_version"]), "expires_in": auth.TOKEN_TTL_S}

    @app.get("/me")
    def me(u: User = Depends(current_user)):
        """Quyền hiện tại, để giao diện biết trang nào mở được. Mỗi route vẫn tự kiểm quyền."""
        guard(u, "me")
        return {"id": u.id, "org_id": u.org_id, "permissions": names_of(u.mask)}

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
        try:
            queue.send([{"job_id": job_id, "image_id": i, "model_version": mv, **task} for i in ids])
        except Exception:
            log.exception("không gửi được job %s", job_id)
            # một phần tin có thể đã lọt vào hàng đợi: `enqueue_failed` làm bên nhận bỏ qua chúng; job đã xong hết thì giữ nguyên
            r = db.jobs.update_one({"_id": job_id, "status": {"$ne": "succeeded"}},
                                   {"$set": {"status": "failed", "error": "enqueue_failed", "finished_at": now, "updated_at": now}})
            if r.matched_count:
                raise HTTPException(503, "queue_unavailable")
        if not task:
            live.add(cache, u.org_id, {"queued": len(ids)})
        return job_id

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
                               {"source": 1, "device": 1, "eye": 1, "width": 1, "height": 1, "case_id": 1, "labels.unified": 1, "qc.flags": 1})
        if d is None:
            raise HTTPException(404, "not_found")
        label = (d.get("labels") or {}).get("unified") or {}
        d["case_id"] = None if d.get("case_id") == "case_unassigned" else d.get("case_id")
        return {"image_id": image_id, **{k: d.get(k) for k in ("source", "device", "eye", "width", "height", "case_id")},
                "label": {k: label.get(k) for k in ("rop_binary", "rop_stage", "aggressive_rop", "plus_status", "treated")},
                "qc_flags": (d.get("qc") or {}).get("flags") or [],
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
        t = db.users.find_one({"_id": uid, "org_id": org})
        if not t:
            raise HTTPException(404, "not_found")
        if uid == u.id:
            raise HTTPException(403, "self_change")
        grant = int(t["grant_mask"]) if body.grant_mask is None else body.grant_mask
        deny = int(t["deny_mask"]) if body.deny_mask is None else body.deny_mask
        old = int(t["grant_mask"])
        if grant < 0 or deny < 0 or (grant & ~old) & ~ORG_GRANTABLE or (grant ^ old) & ~ORG_GRANTABLE:
            # bit ngoài ORG_GRANTABLE (vd. bit 23 do quản trị hệ thống cấp) không được thêm, cũng không được gỡ ở đây
            raise HTTPException(403, "grant_outside_org_grantable")
        if (grant & ~old) & ~u.mask:
            raise HTTPException(403, "grant_bits_not_held")
        role = 0
        for r in db.roles.find({"_id": {"$in": t["roles"]}}, {"mask": 1}):
            role |= int(r["mask"])
        eff = ((role | grant) & ~deny) & int(db.organizations.find_one({"_id": org})["feature_mask"])
        now = datetime.now(timezone.utc)
        res = db.users.update_one({"_id": uid, "perm_version": t["perm_version"]},       # chặn hai lần sửa chen nhau
                                  {"$set": {"grant_mask": Int64(grant), "deny_mask": Int64(deny), "effective_mask": Int64(eff),
                                            "effective_mask_hex": "0x%X" % eff, "updated_at": now}, "$inc": {"perm_version": 1}})
        if res.modified_count != 1:
            raise HTTPException(409, "concurrent_change")
        db.audit_logs.insert_one({"org_id": org, "actor_id": u.id, "action": "user.permission_change", "target": uid, "at": now,
                                  "before": {"grant_mask": "0x%X" % int(t["grant_mask"]), "deny_mask": "0x%X" % int(t["deny_mask"]),
                                             "effective_mask": "0x%X" % int(t["effective_mask"])},
                                  "after": {"grant_mask": "0x%X" % grant, "deny_mask": "0x%X" % deny, "effective_mask": "0x%X" % eff}})
        cache.delete(f"perm:{uid}")   # ghi MongoDB trước, rồi xóa key (không cập nhật key)
        return {"user_id": uid, "effective_mask_hex": "0x%X" % eff, "perm_version": t["perm_version"] + 1}

    @app.get("/admin/models")
    def list_models(u: User = Depends(current_user)):
        guard(u, "models", "MODEL_MANAGE")
        active, version = registry.current(db)
        return {"registry_version": version, "active": active and active["_id"],
                "models": jsonable(list(db.models.find().sort([("created_at", -1), ("_id", 1)])))}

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

    return app


app = create_app() if os.environ.get("ROP_API_AUTOSTART", "1") == "1" else None
