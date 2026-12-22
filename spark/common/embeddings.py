"""Không gian embedding dùng chung (J4, image_vectors, E2): backbone, preprocess_version, trừ vector trung bình."""
import os

import numpy as np

EMB_BACKBONE = os.environ.get("EMB_BACKBONE", "resnet34.a1_in1k")
EMB_PV = os.environ.get("EMB_PV", "pv-0.1")                    # preprocess_version của ảnh đã tính embedding


def centered(vecs):
    """Ma trận n × d → trừ vector trung bình, chuẩn hóa L2 từng dòng (float32). Chưa trừ thì embedding ImageNet của
    hai ảnh đáy mắt bất kỳ đã có cosine ~0,93."""
    v = np.asarray(vecs, np.float32)
    c = v - v.mean(0)
    return c / np.maximum(np.linalg.norm(c, axis=1, keepdims=True), 1e-12)
