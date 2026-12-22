"""Chỉ số chất lượng ảnh cho J3 (đề tài §6.3). Thuần Python + OpenCV, dùng chung cho job và test.

Ảnh giải mã thẳng thành ảnh xám 8 bit bằng cv2.imdecode(IMREAD_GRAYSCALE), cùng cách đo ở khảo sát cho
Ostrava, Shenzhen, FARFUM, ROP-VL (khớp tới 1e-13); HVDROPDB khi khảo sát đo bằng Pillow nên lệch nhẹ.
Ảnh 16 bit bị OpenCV đổi xuống 8 bit, kênh alpha bị bỏ; dữ liệu hiện có chỉ là JPEG/PNG 8 bit.
- brightness: trung bình mức xám; contrast: độ lệch chuẩn mức xám
- blur_lapvar: phương sai Laplacian (CV_64F); phụ thuộc độ phân giải nên chỉ so trong cùng thiết bị
- fov_ratio: tỉ lệ điểm ảnh sáng hơn FOV_THRESHOLD (vùng đáy mắt so với viền đen)
Không đặt ngưỡng "mờ"/"tối" ở đây: ngưỡng theo thiết bị chọn sau khi xem phân phối (A3).
"""
import cv2
import numpy as np

QC_VERSION = "qc-0.1"
FOV_THRESHOLD = 10
FIELDS = ["width", "height", "brightness", "contrast", "blur_lapvar", "fov_ratio"]


def measure(data: bytes) -> dict:
    g = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE) if data else None
    if g is None or g.size == 0:
        return {**{f: None for f in FIELDS}, "flags": ["decode_failed"], "qc_version": QC_VERSION}
    return {"width": int(g.shape[1]), "height": int(g.shape[0]),
            "brightness": float(g.mean()), "contrast": float(g.std()),
            "blur_lapvar": float(cv2.Laplacian(g, cv2.CV_64F).var()),
            "fov_ratio": float((g > FOV_THRESHOLD).mean()),
            "flags": [], "qc_version": QC_VERSION}
