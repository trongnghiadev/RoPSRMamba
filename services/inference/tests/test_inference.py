"""Hàm suy luận: tiền xử lý, nạp và giữ mô hình, từ chối mô hình không khớp. Không dùng dữ liệu thật."""
import hashlib
import io
import os
import tempfile

import cv2
import numpy as np
import pytest

from services.inference import handler
from services.inference.models import DirStore, Models, S3Store
from services.inference.tests.fixtures import add_image, add_model, fundus
from spark.preprocess.transform import PREPROCESS_VERSION, preprocess


@pytest.fixture
def env(tmp_path):
    lake = str(tmp_path / "lake")
    os.makedirs(lake)
    return lake, Models(DirStore(lake), PREPROCESS_VERSION, str(tmp_path / "cache"), threads=1)


def cached(models):
    return sorted(os.listdir(models.dir)) if os.path.isdir(models.dir) else []


def test_logit_comes_from_preprocessed_rgb(env):
    lake, models = env
    a, b = add_model(lake), add_model(lake, version="v2", bias=1.0)
    data = fundus()
    out = handler.infer({"image_key": add_image(lake, data), "models": [a, b]}, models)
    png = preprocess(data)["png"]
    rgb = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)[:, :, ::-1]
    want = (rgb[:, :, 0].mean() - rgb[:, :, 2].mean()) / 255
    assert want > 0.1                                     # đỏ nhiều hơn lam: đảo kênh là sai dấu
    assert [m["id"] for m in out["models"]] == ["tiny:v1", "tiny:v2"]
    assert out["models"][0]["logit"] == pytest.approx(want, abs=1e-4)
    assert out["models"][1]["logit"] == pytest.approx(want + 1, abs=1e-4)
    assert out["models"][0]["prob"] == pytest.approx(1 / (1 + np.exp(-want)), abs=1e-4)
    assert out["silver_sha256"] == hashlib.sha256(png).hexdigest() and out["flags"] == []


def test_model_is_downloaded_once(env):
    lake, models = env
    ev = {"image_key": add_image(lake, fundus()), "models": [add_model(lake)]}
    handler.infer(ev, models)
    s = dict(models.sessions)
    handler.infer(ev, models)
    assert models.downloads == 1 and models.sessions == s
    again = Models(models.store, PREPROCESS_VERSION, models.dir, threads=1)      # tiến trình mới, /tmp còn tệp
    handler.infer(ev, again)
    assert again.downloads == 0


def test_corrupt_cache_is_replaced(env):
    lake, models = env
    m = add_model(lake)
    models.load([(m["id"], m["onnx_sha256"])])
    with open(os.path.join(models.dir, cached(models)[0]), "wb") as f:
        f.write(b"x")
    again = Models(models.store, PREPROCESS_VERSION, models.dir, threads=1)
    again.load([(m["id"], m["onnx_sha256"])])
    assert again.downloads == 1


def test_old_model_is_dropped(env):
    lake, models = env
    key, a, b = add_image(lake, fundus()), add_model(lake), add_model(lake, version="v2", bias=1.0)
    handler.infer({"image_key": key, "models": [a]}, models)
    handler.infer({"image_key": key, "models": [b]}, models)
    assert list(models.sessions) == [("tiny:v2", b["onnx_sha256"])]
    assert cached(models) == [b["onnx_sha256"] + ".onnx"]


def test_old_model_is_dropped_before_loading_new(env, monkeypatch):
    lake, models = env
    a, b = add_model(lake), add_model(lake, version="v2", bias=1.0)
    models.load([(a["id"], a["onnx_sha256"])])
    seen = []
    monkeypatch.setattr(models, "fetch", lambda key, sha: seen.append((dict(models.sessions), cached(models))) or f"{lake}/{key}")
    models.load([(b["id"], b["onnx_sha256"])])
    assert seen == [({}, [])]


def test_partial_download_is_removed(env):
    """Tiến trình bị giết giữa lúc tải để lại tệp tạm của chính mô hình đang dùng."""
    lake, models = env
    m = add_model(lake)
    os.makedirs(models.dir)
    with open(os.path.join(models.dir, m["onnx_sha256"] + ".onnx.abc"), "wb") as f:
        f.write(b"x")
    models.load([(m["id"], m["onnx_sha256"])])
    assert cached(models) == [m["onnx_sha256"] + ".onnx"]


def test_bad_request_keeps_loaded_model(env):
    lake, models = env
    m = add_model(lake)
    models.load([(m["id"], m["onnx_sha256"])])
    with pytest.raises(ValueError):
        models.load([(m["id"], "0" * 64)])
    models.load([(m["id"], m["onnx_sha256"])])
    assert models.downloads == 1


def test_graph_level_comes_from_manifest(env, monkeypatch):
    lake, models = env
    m, levels = add_model(lake, graph_optimization="extended"), []
    monkeypatch.setattr("services.inference.models.open_session", lambda path, level, threads: levels.append(level))
    models.load([(m["id"], m["onnx_sha256"])])
    assert levels == ["extended"]


def test_s3_store():
    class S3:
        def get_object(self, Bucket, Key):
            return {"Body": io.BytesIO(f"{Bucket}/{Key}".encode())}

        def download_file(self, bucket, key, path):
            with open(path, "w") as f:
                f.write(f"{bucket}/{key}")
    s = S3Store.__new__(S3Store)
    s.s3, s.bucket = S3(), "lake"
    assert s.read("a/b") == b"lake/a/b"
    with tempfile.TemporaryDirectory() as d:
        s.download("a/c", f"{d}/x")
        assert open(f"{d}/x").read() == "lake/a/c"


def test_file_not_matching_manifest(env):
    lake, models = env
    m = add_model(lake)
    with open(os.path.join(lake, "models/tiny/v1/model.onnx"), "ab") as f:
        f.write(b"x")
    with pytest.raises(ValueError, match="SHA256"):
        models.load([(m["id"], m["onnx_sha256"])])
    assert cached(models) == [] and models.sessions == {}


@pytest.mark.parametrize("over,sha,match", [
    ({}, "0" * 64, "đã đăng ký"), ({"pv": "pv-0.2"}, None, "tiền xử lý"), ({"onnx_file": "../v2/model.onnx"}, None, "tên tệp")])
def test_refuses_package(env, over, sha, match):
    lake, models = env
    m = add_model(lake, **over)
    with pytest.raises(ValueError, match=match):
        models.load([(m["id"], sha or m["onnx_sha256"])])
    assert models.downloads == 0


@pytest.mark.parametrize("model_id", ["tiny", "../x:v1", "tiny:..", "a/b:v1", ":v1"])
def test_refuses_bad_model_id(env, model_id):
    with pytest.raises(ValueError, match="không hợp lệ"):
        env[1].load([(model_id, "0" * 64)])


def test_refuses_bad_request(env):
    lake, models = env
    key, m = add_image(lake, fundus()), add_model(lake)
    for ev in ({"image_key": "landing/x.png", "models": [m]}, {"image_key": key + "/..", "models": [m]},
               {"image_key": key, "models": []}, {"image_key": key, "models": [m, m]}):
        with pytest.raises(ValueError):
            handler.infer(ev, models)


def test_broken_image_is_a_result(env, monkeypatch):
    lake, models = env
    m = add_model(lake)
    out = handler.infer({"image_key": add_image(lake, b"khong phai anh"), "models": [m]}, models)
    assert out["error"] == "decode_failed" and out["models"] == []

    def boom(_):
        raise cv2.error("x")
    monkeypatch.setattr(handler, "preprocess", boom)
    assert handler.infer({"image_key": add_image(lake, fundus()), "models": [m]}, models)["error"] == "preprocess_failed"

    def no_memory(_):
        e = cv2.error("x")
        e.code = cv2.Error.StsNoMem
        raise e
    monkeypatch.setattr(handler, "preprocess", no_memory)
    with pytest.raises(cv2.error):
        handler.infer({"image_key": add_image(lake, fundus()), "models": [m]}, models)


def test_logit_must_be_finite(env):
    lake, models = env
    m = add_model(lake, bias=float("nan"))
    with pytest.raises(ValueError, match="logit"):
        handler.infer({"image_key": add_image(lake, fundus()), "models": [m]}, models)


def test_missing_image_raises(env):
    lake, models = env
    with pytest.raises(FileNotFoundError):
        handler.infer({"image_key": f"objects/bronze/{'0' * 64}.png", "models": [add_model(lake)]}, models)


def test_sigmoid_extremes():
    assert handler.sigmoid(0) == 0.5 and handler.sigmoid(800) == 1 and handler.sigmoid(-800) == 0
