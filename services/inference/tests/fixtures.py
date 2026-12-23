"""Ảnh tổng hợp và mô hình ONNX tí hon (logit = trung bình kênh đỏ − trung bình kênh lam) theo đúng bố cục gói mô hình."""
import hashlib
import json
import os

import cv2
import numpy as np


def fundus(red=200, blue=40):
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(img, (320, 240), 220, (blue, 90, red), -1)
    return cv2.imencode(".png", img)[1].tobytes()


def tiny_onnx(path, bias=0.0):
    import onnx
    from onnx import TensorProto as T, helper as h
    w = np.array([1, 0, -1], np.float32) / 255
    nodes = [h.make_node("Cast", ["image"], ["f"], to=T.FLOAT), h.make_node("ReduceMean", ["f"], ["m"], axes=[2, 3], keepdims=0),
             h.make_node("MatMul", ["m", "w"], ["d"]), h.make_node("Add", ["d", "b"], ["logit"])]
    g = h.make_graph(nodes, "tiny", [h.make_tensor_value_info("image", T.UINT8, ["n", 3, 512, 512])],
                     [h.make_tensor_value_info("logit", T.FLOAT, ["n"])],
                     [h.make_tensor("w", T.FLOAT, [3], w), h.make_tensor("b", T.FLOAT, [1], [bias])])
    onnx.save(h.make_model(g, opset_imports=[h.make_opsetid("", 17)], ir_version=8), path)


def add_model(lake, name="tiny", version="v1", bias=0.0, pv="pv-0.1", **over):
    d = os.path.join(lake, "models", name, version)
    os.makedirs(d, exist_ok=True)
    tiny_onnx(os.path.join(d, "model.onnx"), bias)
    with open(os.path.join(d, "model.onnx"), "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(d, "_manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"onnx_file": "model.onnx", "onnx_sha256": sha, "preprocess_version": pv, "graph_optimization": "all", **over}, f)
    return {"id": f"{name}:{version}", "onnx_sha256": sha}


def add_image(lake, data):
    key = f"objects/bronze/{hashlib.sha256(data).hexdigest()}.png"
    os.makedirs(os.path.join(lake, "objects/bronze"), exist_ok=True)
    with open(os.path.join(lake, key), "wb") as f:
        f.write(data)
    return key
