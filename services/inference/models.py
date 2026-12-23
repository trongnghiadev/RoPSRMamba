"""Nạp mô hình ONNX đã đăng ký từ `models/<tên>/<phiên bản>/` (spark/jobs/j1_models.py chép sang) và giữ sẵn để dùng lại.

Bên gọi đưa kèm `onnx_sha256` lấy từ document `models` trên MongoDB; gói trên S3 phải khớp số đó thì mới được chạy."""
import hashlib
import json
import os
import re
import shutil
import uuid

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")     # cùng luật với j1_models.py: không có "/", không bắt đầu bằng "."
SHA = re.compile(r"[0-9a-f]{64}")
LEVELS = {"all": "ORT_ENABLE_ALL", "extended": "ORT_ENABLE_EXTENDED"}


class S3Store:
    def __init__(self, bucket):
        import boto3
        self.s3, self.bucket = boto3.client("s3"), bucket

    def read(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def download(self, key, path):
        self.s3.download_file(self.bucket, key, path)


class DirStore:
    """Thư mục cục bộ có cùng bố cục với bucket, chỉ để chạy thử trên máy."""
    def __init__(self, root):
        self.root = root

    def read(self, key):
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def download(self, key, path):
        shutil.copyfile(os.path.join(self.root, key), path)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cpus():
    """Số CPU được cấp. ONNX Runtime tự đoán theo số nhân của máy chủ, có thể nhiều hơn phần Lambda cấp."""
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()


def open_session(path, level, threads):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    o.graph_optimization_level = getattr(ort.GraphOptimizationLevel, LEVELS[level])
    return ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])


class Models:
    def __init__(self, store, preprocess_version, cache_dir="/tmp/models", threads=None):
        self.store, self.pv, self.dir = store, preprocess_version, cache_dir
        self.threads = threads or cpus()
        self.sessions, self.downloads = {}, 0

    def get(self, model_id, sha):
        """Session của `<tên>:<phiên bản>`. Lỗi nào cũng ném ra: không bao giờ chạy tệp chưa đúng SHA256."""
        if (model_id, sha) not in self.sessions:
            name, _, version = model_id.partition(":")
            if not NAME.fullmatch(name) or not NAME.fullmatch(version) or not SHA.fullmatch(sha):
                raise ValueError(f"mô hình không hợp lệ: {model_id} {sha}")
            base = f"models/{name}/{version}/"
            m = json.loads(self.store.read(base + "_manifest.json"))
            if m["onnx_sha256"] != sha:
                raise ValueError(f"{model_id}: onnx_sha256 trong gói khác số đã đăng ký")
            if m["preprocess_version"] != self.pv:
                raise ValueError(f"{model_id}: cần tiền xử lý {m['preprocess_version']}, image này có {self.pv}")
            if not NAME.fullmatch(m["onnx_file"]):
                raise ValueError(f"{model_id}: tên tệp không hợp lệ: {m['onnx_file']}")
            self.sessions[model_id, sha] = open_session(self.fetch(base + m["onnx_file"], sha), m["graph_optimization"], self.threads)
        return self.sessions[model_id, sha]

    def fetch(self, key, sha):
        path = os.path.join(self.dir, f"{sha}.onnx")
        if os.path.exists(path) and sha256_file(path) == sha:
            return path
        os.makedirs(self.dir, exist_ok=True)
        tmp = f"{path}.{uuid.uuid4().hex}"
        try:
            self.store.download(key, tmp)
            self.downloads += 1
            if sha256_file(tmp) != sha:
                raise ValueError(f"{key}: SHA256 của tệp khác số đã đăng ký")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return path

    def keep(self, wanted):
        """Bỏ mô hình không còn dùng: bộ nhớ và /tmp chỉ đủ cho bộ đang phục vụ. Gọi trước khi nạp bộ mới."""
        for key in [k for k in self.sessions if k not in wanted]:
            del self.sessions[key]
        shas = {sha for _, sha in wanted}
        for f in os.listdir(self.dir) if os.path.isdir(self.dir) else []:
            if f.split(".")[0] not in shas:
                os.remove(os.path.join(self.dir, f))
