"""Nội dung tệp tải lên khi phát lại, và S3 giả trên đĩa."""
import io
import os
import struct
import zlib

import cv2
import numpy as np

from services.inference.models import DirStore
from spark.qc.paths import local_path


def mark(data, text):
    """Thêm một chú thích vào JPEG/PNG: SHA256 khác đi, pixel không đổi. Ingest bỏ chú thích này khi ghi bronze."""
    note = f"replay {text}".encode()
    if data[:2] == b"\xff\xd8":
        return data[:2] + b"\xff\xfe" + struct.pack(">H", len(note) + 2) + note + data[2:]
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        end = 8 + 12 + struct.unpack(">I", data[8:12])[0]                # sau IHDR
        body = b"tEXt" + b"Comment\0" + note
        return data[:end] + struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body)) + data[end:]
    raise ValueError("chỉ đánh dấu được JPEG và PNG")


def damage(data, kind):
    """Cùng mức hỏng với E14: tối đi một nửa, hoặc mờ Gauss sigma 2."""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    img = (img * 0.5).astype(np.uint8) if kind == "dark" else cv2.GaussianBlur(img, (0, 0), 2)
    return cv2.imencode(".png", img)[1].tobytes()


def content(item, raw):
    with open(local_path(raw, item.source, item.path), "rb") as f:
        data = f.read()
    if item.incident in ("dark", "blur"):
        data = damage(data, item.incident)
    return mark(data, f"{item.org} {item.copy}") if item.incident else data


class FolderS3:
    """Phần của boto3 mà ingest dùng, trên một thư mục."""
    def __init__(self, root):
        self.root, self.meta = root, {}

    def _path(self, key):
        path = os.path.abspath(os.path.join(self.root, key))
        if os.path.commonpath([path, os.path.abspath(self.root)]) != os.path.abspath(self.root):
            raise ValueError(f"key ra ngoài thư mục: {key}")
        return path

    def put_object(self, Bucket, Key, Body, ContentType=None, Metadata=None):
        path = self._path(Key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(Body)
        self.meta[Key] = Metadata or {}

    def get_object(self, Bucket, Key):
        with open(self._path(Key), "rb") as f:
            return {"Body": io.BytesIO(f.read()), "Metadata": self.meta.get(Key, {})}


class LakeStore(DirStore):
    """Ảnh đọc từ thư mục của lần phát lại, mô hình đọc từ lakehouse."""
    def __init__(self, root, lake):
        super().__init__(root)
        self.lake = DirStore(lake)

    def read(self, key):
        return self.lake.read(key) if key.startswith("models/") else super().read(key)

    def download(self, key, path):
        self.lake.download(key, path)
