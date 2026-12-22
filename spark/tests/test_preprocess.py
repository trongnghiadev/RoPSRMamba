"""J5: tiền xử lý (spark/preprocess/transform.py) và đóng gói shard (spark/jobs/j5_preprocess.py)."""
import hashlib
import json
import tarfile

import cv2
import numpy as np
import pytest

from spark.preprocess.transform import PREPROCESS_VERSION, SIZE, fov_mask, letterbox, preprocess


def fundus(w, h, r, cx=None, cy=None, text=False):
    """Ảnh giả đáy mắt: nền đen, đĩa đỏ cam bán kính r, có thể kèm chữ trắng ở góc (như overlay thiết bị)."""
    img = np.zeros((h, w, 3), np.uint8)
    cv2.circle(img, (cx if cx is not None else w // 2, cy if cy is not None else h // 2), r, (40, 90, 200), -1)
    if text:
        cv2.putText(img, "OD 2021", (5, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return cv2.imencode(".png", img)[1].tobytes()


def decode(png):
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)


@pytest.mark.parametrize("w,h,r", [(1440, 1080, 520), (640, 480, 230), (2040, 2040, 1000), (300, 300, 140)])
def test_size_and_crop(w, h, r):
    o = preprocess(fundus(w, h, r, text=True))
    out = decode(o["png"])
    assert out.shape == (SIZE, SIZE, 3) and o["flags"] == []
    x, y, cw, ch = o["crop"]
    assert abs(cw - ch) <= 0.05 * cw                       # đĩa tròn → khung vuông, chữ góc không kéo khung ra
    assert abs(cw - 2 * r) <= 0.06 * 2 * r
    assert np.all(out[0, 0] == 0) and np.all(out[-1, -1] == 0)   # góc ngoài FOV đen


def test_no_distortion():
    """Ảnh 2:1 không có FOV → giữ khung, thu cạnh dài về 512, cạnh ngắn 256, đệm đen ở giữa."""
    img = np.full((400, 800, 3), 128, np.uint8)
    out, s, (ox, oy) = letterbox(img)
    assert out.shape == (SIZE, SIZE, 3) and s == SIZE / 800 and (ox, oy) == (0, 128)
    assert np.all(out[:128] == 0) and np.all(out[128 + 256:] == 0) and np.all(out[128:128 + 256] == 128)


def test_partial_fov_dark_bottom_kept():
    """FOV bị cắt mép trên/dưới (Shenzhen, ROP-VL) và vùng tối bên trong FOV không bị khoét (bao lồi)."""
    img = np.zeros((512, 512, 3), np.uint8)
    cv2.circle(img, (256, 256), 300, (40, 90, 200), -1)
    img[380:430, 200:300] = 3                              # vùng tối trong FOV
    mask, _ = fov_mask(img)
    assert mask[405, 250] == 1 and mask[0, 0] == 0
    o = preprocess(cv2.imencode(".png", img)[1].tobytes())
    assert o["flags"] == [] and o["crop"][2] == 512 and decode(o["png"]).shape == (SIZE, SIZE, 3)


def test_fov_not_found_and_decode_failed():
    black = cv2.imencode(".png", np.zeros((200, 300, 3), np.uint8))[1].tobytes()
    o = preprocess(black)
    assert o["flags"] == ["fov_not_found"] and decode(o["png"]).shape == (SIZE, SIZE, 3)
    assert preprocess(b"not an image") == {"png": None, "crop": None, "scale": None, "flags": ["decode_failed"]}
    assert preprocess(b"")["flags"] == ["decode_failed"]


def test_deterministic():
    data = fundus(1440, 1080, 520, text=True)
    a, b = preprocess(data), preprocess(data)
    assert hashlib.sha256(a["png"]).digest() == hashlib.sha256(b["png"]).digest() and PREPROCESS_VERSION == "pv-0.1"


def test_dark_rim_kept_and_noisy_background():
    """Võng mạc rất tối ở rìa (giá trị 10–14, dưới ngưỡng kênh đỏ 15 cũ) vẫn trong FOV; nền xám nhiễu không bị coi là FOV."""
    img = np.zeros((600, 600, 3), np.uint8)
    cv2.circle(img, (300, 300), 280, (40, 90, 200), -1)
    img[420:] = np.where(img[420:] > 0, 12, 0).astype(np.uint8)   # nửa dưới tối
    mask, _ = fov_mask(img)
    assert mask[560, 300] == 1 and mask[5, 5] == 0
    rng = np.random.default_rng(0)
    noisy = rng.integers(10, 30, (480, 640, 3)).astype(np.uint8)
    cv2.circle(noisy, (320, 240), 200, (60, 110, 210), -1)
    m2, bbox = fov_mask(noisy)
    assert abs(int(bbox[2]) - 400) <= 12 and m2[5, 5] == 0


def test_bright_frame_fov_not_found():
    o = preprocess(cv2.imencode(".png", np.full((300, 400, 3), 240, np.uint8))[1].tobytes())
    assert o["flags"] == ["fov_not_found"] and o["crop"] == [0, 0, 400, 300]


def test_tar_deterministic_and_manifest(tmp_path):
    from spark.preprocess.shards import write_manifest, write_tar
    members = [("a.png", b"\x89PNG..."), ("a.json", b'{"image_id":"a"}')]
    h1 = write_tar(str(tmp_path / "x/s1.tar"), members)
    h2 = write_tar(str(tmp_path / "y/s1.tar"), members)
    assert h1 == h2 and hashlib.sha256((tmp_path / "x/s1.tar").read_bytes()).hexdigest() == h1
    with tarfile.open(tmp_path / "x/s1.tar") as t:
        assert [m.name for m in t] == ["a.png", "a.json"] and all(m.mtime == 0 and m.uid == 0 for m in t)
    assert not list(tmp_path.rglob("*.tmp"))
    m = write_manifest(str(tmp_path), "pv-t", {"size": 1}, [{"shard": 1, "uri": "u1", "n": 2, "sha256": "b"},
                                                           {"shard": 0, "uri": "u0", "n": 3, "sha256": "a"}])
    on_disk = json.load(open(tmp_path / "shards/pv=pv-t/manifest.json", encoding="utf-8"))
    assert on_disk == m and m["n"] == 5 and [s["shard"] for s in m["shards"]] == [0, 1]
    with pytest.raises(SystemExit):
        write_manifest(str(tmp_path), "pv-t", {}, [{"shard": 0, "uri": "u", "n": 1, "sha256": "a"},
                                                   {"shard": 0, "uri": "u", "n": 1, "sha256": "a"}])
