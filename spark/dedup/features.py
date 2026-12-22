"""Đặc trưng cho J4 khử trùng (đề tài §6.3, `J4_dedup`). Thuần Python + OpenCV, dùng chung cho job và test.

- pHash 64 bit: ảnh xám thu về 32×32 (INTER_AREA), DCT, khối 8×8 tần số thấp, bit = hệ số > trung vị của khối.
  Chỉ dùng để lọc ứng viên: ảnh đáy mắt giống nhau ở độ phân giải thấp nên pHash gần nhau chưa phải là trùng.
- Bộ mô tả mạch máu: kênh xanh lá thu về 128×128, trừ Gaussian sigma 2 (lọc thông cao giữ mạch máu), lấy
  vùng trung tâm 64×64 (bỏ viền tròn), trừ trung bình, chuẩn hóa L2, lưu float16. Tích vô hướng hai bộ mô tả là
  hệ số tương quan, dùng để xác nhận cặp trùng.
"""
import cv2
import numpy as np

FEATURE_VERSION = "dd-0.1"
SIDE, SIGMA = 128, 2.0
DESC_LEN = (SIDE // 2) ** 2


def phash64(img_bgr) -> int:
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    d = cv2.dct(cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8]
    bits = (d > np.median(d)).flatten()
    v = int(np.packbits(bits).view(">u8")[0])
    return v - (1 << 64) if v >= 1 << 63 else v                    # int64 có dấu cho Spark LongType


def vessel_desc(img_bgr) -> bytes:
    ch = img_bgr[:, :, 1] if img_bgr.ndim == 3 else img_bgr
    g = cv2.resize(ch, (SIDE, SIDE), interpolation=cv2.INTER_AREA).astype(np.float32)
    h = g - cv2.GaussianBlur(g, (0, 0), SIGMA)
    m = SIDE // 4
    v = h[m:SIDE - m, m:SIDE - m].ravel()
    v = v - v.mean()
    n = np.linalg.norm(v)
    return (v / n if n > 0 else v).astype(np.float16).tobytes()


def corr(a: bytes, b: bytes) -> float:
    return float(np.frombuffer(a, np.float16).astype(np.float32) @ np.frombuffer(b, np.float16).astype(np.float32))


def hamming(a: int, b: int) -> int:
    return bin((a ^ b) & ((1 << 64) - 1)).count("1")


def features(data: bytes):
    """(phash, desc) hoặc (None, None) nếu không giải mã được."""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if img is None or img.size == 0:
        return None, None
    return phash64(img), vessel_desc(img)
