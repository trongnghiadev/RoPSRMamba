"""Grad-CAM trên mô hình nhỏ tính tay được."""
import cv2
import numpy as np
import pytest

from services.inference import handler, models as models_mod
from services.inference.gradcam import RAMP, GradCam, overlay
from services.inference.models import DirStore, Models, open_session
from services.inference.tests.fixtures import add_image, add_model, fundus, pooled_onnx


def build(tmp_path, **kw):
    pooled_onnx(str(tmp_path / "m.onnx"), **kw)
    return GradCam(str(tmp_path / "m.onnx"), lambda b: open_session(b, "all", 1))


def image():
    x = np.zeros((1, 3, 512, 512), np.uint8)
    x[0, 0, :256, :256] = 200                      # đỏ ở góc trên trái: đẩy lên
    x[0, 2, 256:, 256:] = 100                      # lam ở góc dưới phải: kéo xuống
    return x


def test_linear_head(tmp_path):
    z, cam, share = build(tmp_path)(image())
    assert cam.shape == (512, 512) and z == pytest.approx((200 - 100) / 255 / 4, abs=1e-5)
    assert cam[:256, :256] == pytest.approx(200 / 255 / 512**2, rel=1e-3) and cam[256:].max() == 0 and cam[:, 256:].max() == 0
    assert share == pytest.approx(2 / 3, abs=1e-3)


def test_nonlinear_head(tmp_path):
    """logit = (đỏ − lam)²: đạo hàm 2(đỏ − lam) tại giá trị đã gộp."""
    z, cam, _ = build(tmp_path, square=True)(image())
    d = (200 - 100) / 255 / 4
    assert z == pytest.approx(d * d, abs=1e-5) and cam[0, 0] == pytest.approx(2 * d * 200 / 255 / 512**2, rel=1e-3)


def test_nothing_pushes_up(tmp_path):
    x = image()
    x[0, 0] = 0
    _, cam, share = build(tmp_path)(x)
    assert cam.max() == 0 and share == 0
    assert build(tmp_path)(np.zeros_like(x))[2] == 0


def test_model_without_pooling_is_refused(tmp_path):
    with pytest.raises(ValueError, match="GlobalAveragePool"):
        build(tmp_path, pool=False)


def test_head_must_only_use_the_pooled_values(tmp_path):
    with pytest.raises(ValueError, match="bước gộp"):
        build(tmp_path, skip=True)


def test_overlay():
    img = np.full((512, 512, 3), 90, np.uint8)
    png, cam = cv2.imencode(".png", img)[1].tobytes(), np.zeros((16, 16))
    cam[2, 2] = 5.0
    show = lambda c, s: cv2.imdecode(np.frombuffer(overlay(png, c, s), np.uint8), 1).astype(int)      # noqa: E731
    strong, weak = show(cam, 1.0), show(cam, 0.1)
    assert overlay(png, cam, 1.0)[8:12] == b"WEBP" and strong.shape == (512, 512, 3)
    assert strong[80, 80, 0] - strong[80, 80, 2] > 50 and abs(strong[400, 400] - 90).max() <= 3      # xanh đúng chỗ, chỗ khác giữ nguyên
    assert abs(weak - 90).max() < 15 and abs(show(cam * 0, 0.0) - 90).max() <= 3


def test_color_gets_lighter_with_heat():
    light = (RAMP / 255) ** 2.2 @ [0.0722, 0.7152, 0.2126]
    assert RAMP.shape == (256, 3) and (np.diff(light) > 0).all()
    assert RAMP[[0, 85, 170, 255]].tolist() == [[0x54, 0x25, 0x17], [0xD8, 0x4E, 0x1D], [0xE9, 0xA5, 0x0E], [0xF9, 0xE8, 0x67]]      # BGR


def test_overlay_blends_by_heat_and_share():
    img = np.full((512, 512, 3), 90, np.uint8)
    out = cv2.imdecode(np.frombuffer(overlay(cv2.imencode(".png", img)[1].tobytes(), np.ones((16, 16)), 2 / 3), np.uint8), 1)
    # nhiệt 2/3 ở mọi điểm: màu thứ ba, phủ 0,6 · 2/3 = 40 %
    assert abs(out[256, 256] - (0.6 * 90 + 0.4 * np.array([0xE9, 0xA5, 0x0E]))).max() <= 3


def test_explain_uses_the_registered_file(tmp_path):
    lake = str(tmp_path)
    m, key = add_model(lake, make=pooled_onnx), add_image(lake, fundus())
    models = Models(DirStore(lake), handler.PREPROCESS_VERSION, cache_dir=str(tmp_path / "c"))
    a = handler.infer({"image_key": key, "models": [m]}, models)
    e = handler.explain({"image_key": key, "model": m}, models)
    assert e["prob"] == pytest.approx(a["models"][0]["prob"], abs=1e-6) and e["silver_sha256"] == a["silver_sha256"]
    assert e["peak"] > 0 and models.downloads == 1 and len(models.sessions) == len(models.cams) == 1
    other = add_model(lake, "khac", make=pooled_onnx, bias=1.0)
    handler.infer({"image_key": key, "models": [other]}, models)
    assert models.cams == {}                                       # đổi mô hình thì bỏ cả phần Grad-CAM
    assert handler.explain({"image_key": add_image(lake, b"hong"), "model": m}, models) == {"error": "decode_failed"}
    with pytest.raises(ValueError):
        handler.explain({"image_key": key, "model": {**m, "onnx_sha256": "0" * 64}}, models)


def test_switching_models_and_bad_input(tmp_path, monkeypatch):
    lake = str(tmp_path)
    a, b = add_model(lake, make=pooled_onnx, graph_optimization="extended"), add_model(lake, "khac", make=pooled_onnx, bias=1.0)
    key, levels = add_image(lake, fundus()), []
    monkeypatch.setattr(models_mod, "open_session", lambda p, level, n: levels.append(level) or open_session(p, level, n))
    models = Models(DirStore(lake), handler.PREPROCESS_VERSION, cache_dir=str(tmp_path / "c"))
    handler.infer({"image_key": key, "models": [b]}, models)
    levels.clear()
    handler.explain({"image_key": key, "model": a}, models)
    assert levels == ["extended"] * 2 and models.sessions == {} and len(list((tmp_path / "c").iterdir())) == 1
    with pytest.raises(ValueError, match="image_key"):
        handler.explain({"image_key": "models/x", "model": a}, models)
    monkeypatch.setattr(models, "cam", lambda *_: type("C", (), {"layer": "A", "__call__": lambda s, x: (float("nan"), np.ones((2, 2)), 1.0)})())
    with pytest.raises(ValueError, match="hữu hạn"):
        handler.explain({"image_key": key, "model": a}, models)


def test_last_pooling_layer_is_used(tmp_path):
    """Khối SE cũng dùng GlobalAveragePool; phải lấy lớp cuối."""
    _, cam, _ = build(tmp_path, extra_pool=True)(image())
    assert cam[:256, :256] == pytest.approx(200 / 255 / 512**2, rel=1e-3)


def test_store_write(tmp_path):
    DirStore(str(tmp_path)).write("outputs/j/i/g.webp", b"x", "image/webp")
    assert (tmp_path / "outputs/j/i/g.webp").read_bytes() == b"x"
