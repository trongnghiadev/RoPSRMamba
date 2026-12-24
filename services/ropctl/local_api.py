"""API trên máy có đủ ảnh và Grad-CAM, để xem trang web mà không cần AWS.

    uvicorn --factory services.ropctl.local_api:build --host 127.0.0.1 --port 8000

Giống services.api.app.main, thêm hai phần thay cho AWS:
- S3: ảnh lấy từ `data/raw`, bản xem và thumbnail tạo lúc được hỏi bằng đúng mã của ingest và J5; mô hình ở `work/lake/models/`;
  Grad-CAM ghi vào `work/local_api/`.
- SQS + Lambda: hàng đợi trong bộ nhớ gọi thẳng mã suy luận. Tắt API là mất tin đang chờ, job đó nằm ở `queued`.

Biến môi trường ngoài các biến của API: RAW_DIR, LAKE_DIR, OUT_DIR.
"""
import hashlib
import hmac
import os
import re
import time
from urllib.parse import quote

from fastapi import HTTPException, Query, Response

from services.api.app import auth
from services.api.app.main import create_app
from services.inference import handler, worker
from services.inference.models import DirStore, Models
from services.ingest import imaging
from services.ropctl.queues import LocalQueue
from spark.qc.paths import local_path

IMAGE = re.compile(r"objects/(bronze|thumbs|silver/pv=[\w.-]+)/([0-9a-f]{64})\.(jpg|png|tif|webp)")
OUTPUT = re.compile(r"outputs/[\w-]+/[0-9a-f]{64}/gradcam\.webp")
TYPES = {"jpg": "image/jpeg", "png": "image/png", "tif": "image/tiff", "webp": "image/webp"}


class LocalFiles:
    """Đọc và ghi theo key của bucket. `db` gán sau khi có API."""
    def __init__(self, raw, lake, out):
        self.raw, self.lake, self.out, self.db = raw, DirStore(lake), DirStore(out), None

    def original(self, image_id):
        img = self.db.images.find_one({"_id": image_id}, {"source": 1, "source_path": 1})
        if img is None:
            raise FileNotFoundError(image_id)
        with open(local_path(self.raw, img["source"], img["source_path"]), "rb") as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() != image_id:
            raise FileNotFoundError(f"{image_id}: tệp trên máy có nội dung khác")
        return data

    def read(self, key):
        if key.startswith("models/"):
            return self.lake.read(key)
        if OUTPUT.fullmatch(key):
            return self.out.read(key)
        m = IMAGE.fullmatch(key)
        if m is None:
            raise FileNotFoundError(key)
        kind, image_id, _ = m.groups()
        data = self.original(image_id)
        clean = imaging.strip_metadata(data, imaging.inspect(data)[0])
        if kind == "bronze":
            return clean
        if kind == "thumbs":
            return imaging.thumbnail(clean)
        png = handler.silver(clean)["png"] if kind == f"silver/pv={handler.PREPROCESS_VERSION}" else None
        if png is None:
            raise FileNotFoundError(key)
        return png

    def download(self, key, path):
        self.lake.download(key, path)

    def write(self, key, data, content_type):
        if not OUTPUT.fullmatch(key):
            raise ValueError(f"key lạ: {key}")
        self.out.write(key, data, content_type)

    # ---------- đường dẫn tạm, cùng ý với presigned URL: ai có đường dẫn thì đọc được đúng tệp đó tới lúc hết hạn

    @staticmethod
    def sign(key, until):
        return hmac.new(auth.SECRET, f"file\n{key}\n{until}".encode(), hashlib.sha256).hexdigest()

    def url(self, key, seconds):
        until = int(time.time()) + seconds
        return f"/files/{quote(key)}?until={until}&sig={self.sign(key, until)}"


def build(mongo_uri=None, mongo_db=None, redis_url=None, **kw):
    out = os.environ.get("OUT_DIR", "work/local_api")
    files = LocalFiles(os.environ.get("RAW_DIR", "data/raw"), os.environ.get("LAKE_DIR", "work/lake"), out)
    models = Models(files, handler.PREPROCESS_VERSION, os.path.join(out, "models"), threads=2)
    queue = LocalQueue(lambda e: worker.handle(e, app.state.db, app.state.cache, lambda x: handler.infer(x, models),
                                               lambda x: handler.explain(x, models), files.write), workers=1)
    app = create_app(mongo_uri, mongo_db, redis_url, queue=queue, storage=files, **kw)
    app.state.queue, files.db = queue, app.state.db

    @app.get("/files/{key:path}")
    def get_file(key: str, until: int = Query(), sig: str = Query()):
        if until < time.time() or not hmac.compare_digest(sig.encode(), files.sign(key, until).encode()):
            raise HTTPException(403, "link_expired")
        try:
            data = files.read(key)
        except (FileNotFoundError, imaging.BadImage):
            raise HTTPException(404, "file_not_found")
        return Response(data, media_type=TYPES[key.rsplit(".", 1)[1]], headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})

    return app
