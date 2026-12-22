"""Tiền xử lý ảnh silver cho J5 (đề tài §6.3 `J5_preprocess`), phiên bản `pv-0.1`. Thuần Python + OpenCV.

1. Crop FOV: mặt nạ = kênh đỏ > FOV_THRESHOLD (viền ngoài đáy mắt gần đen ở mọi kênh, kênh đỏ sáng nhất trong
   vùng đáy mắt), mở hình thái để bỏ chữ/điểm lẻ, lấy thành phần liên thông lớn nhất rồi lấp bằng bao lồi (vùng tối
   bên trong FOV, ví dụ đáy ảnh Phoenix ICON, không bị khoét lỗ), crop theo khung bao + lề.
   Không tìm được FOV (thành phần lớn nhất < MIN_FOV_FRACTION ảnh) → giữ nguyên khung ảnh, cờ `fov_not_found`.
2. Thu về cạnh dài SIZE (INTER_AREA khi thu nhỏ, INTER_CUBIC khi phóng), giữ tỉ lệ, đệm đen về SIZE × SIZE ở giữa:
   không méo ảnh.
3. Chuẩn hóa màu: CLAHE trên kênh L của Lab (clipLimit CLAHE_CLIP, lưới CLAHE_TILE), chỉ trong FOV; ngoài FOV giữ đen.
Đầu ra PNG 8 bit 3 kênh; mã hóa xác định (cùng đầu vào, cùng OpenCV → cùng byte) để dựng lại data_version cho
cùng checksum (E6).
"""
import cv2
import numpy as np

PREPROCESS_VERSION = "pv-0.1"
SIZE = 512
FOV_THRESHOLD = 15
MIN_FOV_FRACTION = 0.2
MARGIN = 0.02
CLAHE_CLIP, CLAHE_TILE = 2.0, 8
PARAMS = {"size": SIZE, "fov_threshold": FOV_THRESHOLD, "min_fov_fraction": MIN_FOV_FRACTION, "margin": MARGIN,
          "clahe_clip": CLAHE_CLIP, "clahe_tile": CLAHE_TILE, "color": "clahe_lab_l", "pad": "black_center"}


def fov_mask(img):
    red = img[:, :, 2] if img.ndim == 3 else img
    m = (red > FOV_THRESHOLD).astype(np.uint8)
    k = max(3, (min(img.shape[:2]) // 100) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 1:
        return None
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[i, cv2.CC_STAT_AREA] < MIN_FOV_FRACTION * m.size:
        return None
    cs, _ = cv2.findContours((lab == i).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull = np.zeros_like(m)
    cv2.fillPoly(hull, [cv2.convexHull(np.vstack(cs))], 1)
    return hull, stats[i, :4]


def crop_box(shape, bbox):
    h, w = shape[:2]
    x, y, bw, bh = (int(v) for v in bbox)
    mx, my = int(round(MARGIN * bw)), int(round(MARGIN * bh))
    x0, y0 = max(0, x - mx), max(0, y - my)
    return x0, y0, min(w, x + bw + mx) - x0, min(h, y + bh + my) - y0


def letterbox(img, size=SIZE):
    h, w = img.shape[:2]
    s = size / max(h, w)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    out = np.zeros((size, size) + img.shape[2:], img.dtype)
    ox, oy = (size - nw) // 2, (size - nh) // 2
    out[oy:oy + nh, ox:ox + nw] = r
    return out, s, (ox, oy)


def preprocess(data: bytes) -> dict:
    """bytes ảnh gốc → {png, crop (x, y, w, h), scale, flags}; giải mã hỏng → png None, cờ decode_failed."""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if img is None or img.size == 0:
        return {"png": None, "crop": None, "scale": None, "flags": ["decode_failed"]}
    flags = []
    f = fov_mask(img)
    if f is None:
        box, mask = (0, 0, img.shape[1], img.shape[0]), np.ones(img.shape[:2], np.uint8)
        flags.append("fov_not_found")
    else:
        box = crop_box(img.shape, f[1])
        mask = f[0]
    x, y, w, h = box
    c, cm = img[y:y + h, x:x + w], mask[y:y + h, x:x + w]
    lab = cv2.cvtColor(c, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=(CLAHE_TILE, CLAHE_TILE)).apply(lab[:, :, 0])
    c = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR) * cm[:, :, None]
    out, s, _ = letterbox(c)
    ok, png = cv2.imencode(".png", out, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    assert ok
    return {"png": png.tobytes(), "crop": [int(x), int(y), int(w), int(h)], "scale": float(s), "flags": flags}
