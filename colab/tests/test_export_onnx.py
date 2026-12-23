"""Xuất ONNX: chuẩn hóa nằm trong đồ thị, khớp PyTorch, INT8 chỉ được chọn khi đủ điều kiện, tệp đo ngắt giữa chừng đọc lại được."""
import io
import os
import sys

import numpy as np
import pytest

torch = pytest.importorskip("torch")
ort = pytest.importorskip("onnxruntime")
pytest.importorskip("onnx")
from PIL import Image  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import export_onnx as ex  # noqa: E402

MEAN, STD = (0.5, 0.4, 0.3), (0.2, 0.3, 0.4)


def net(seed=0):
    torch.manual_seed(seed)
    return torch.nn.Sequential(torch.nn.Conv2d(3, 8, 3, padding=1), torch.nn.BatchNorm2d(8), torch.nn.ReLU(), torch.nn.Dropout(0.5),
                               torch.nn.AdaptiveAvgPool2d(1), torch.nn.Flatten(), torch.nn.Linear(8, 1))


def rows(n=24, size=16):
    rng, out = np.random.default_rng(0), []
    for i in range(n):
        buf = io.BytesIO()
        Image.fromarray(rng.integers(0, 256, (size, size, 3), dtype=np.uint8)).save(buf, "PNG")
        out.append((buf.getvalue(), {"image_id": f"i{i}", "split_group": f"g{i // 2}", "source": "ab"[i % 3 == 0], "rop_binary": int(i % 4 == 0)}))
    return out


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("onnx") / "model.onnx")
    m = ex.Served(net(), MEAN, STD)
    ex.export(m, path, 16)
    return m, path


def test_graph_normalizes_like_training(exported):
    m, path = exported
    r = rows()
    x = torch.from_numpy(ex.pixels(r))
    with torch.no_grad():
        want = m.model(ex.tcnn.normalize(ex.tcnn.to_input(x, 16, "cpu"), (MEAN, STD))).squeeze(1).numpy()
    np.testing.assert_allclose(ex.logits(ex.session(path), r, batch=5), want, atol=1e-5)      # lô lẻ: số ảnh N thay đổi được


def test_opset_input_output(exported):
    import onnx
    m = onnx.load(exported[1])
    assert [o.version for o in m.opset_import if o.domain in ("", "ai.onnx")] == [17]
    s = ex.session(exported[1])
    assert [(i.name, i.type, i.shape[1:]) for i in s.get_inputs()] == [("image", "tensor(uint8)", [3, 16, 16])]
    assert [o.name for o in s.get_outputs()] == ["logit"]


def test_parity_sees_a_different_model(exported):
    m, path = exported
    assert ex.parity(m, ex.session(path), rows())["max_prob"] < ex.TOL
    assert ex.parity(ex.Served(net(1), MEAN, STD), ex.session(path), rows())["max_prob"] > ex.TOL


@pytest.mark.parametrize("kind", ["int8_dynamic", "int8_static"])
def test_quantized_runs_and_stays_close(exported, tmp_path, kind):
    out = str(tmp_path / "q.onnx")
    ex.quantize(exported[1], out, rows(8), kind)
    a, b = (ex.prob(ex.logits(ex.session(p), rows())) for p in (exported[1], out))
    assert 0 < np.abs(a - b).max() < 0.05
    assert os.listdir(tmp_path) == ["q.onnx"]


def test_spread_covers_cells_and_prefers_new_groups():
    r = rows()
    pick = ex.spread(r, 8)
    assert len({m["image_id"] for _, m in pick}) == 8 and [m["image_id"] for _, m in pick] == [m["image_id"] for _, m in ex.spread(r, 8)]
    assert {(m["source"], m["rop_binary"]) for _, m in pick} == {(m["source"], m["rop_binary"]) for _, m in r}
    assert len(ex.spread(r, 100)) == len(r)
    same = [(b"", {"image_id": str(i), "split_group": "lớn" if i < 20 else f"g{i}", "source": "a", "rop_binary": 0}) for i in range(24)]
    assert len({m["split_group"] for _, m in ex.spread(same, 5)}) == 5


def test_choose_needs_both_conditions():
    def q(lo):
        return {"vs_fp32": {"diff": 0.0, "ci95": [lo, 0.0]}}
    int8 = {"int8_dynamic": q(-0.002), "int8_static": q(-0.02)}
    assert ex.choose(int8, {"int8_dynamic": 1.2, "int8_static": 3.0}) == "fp32"          # một cái chậm, một cái kém
    assert ex.choose(int8, {"int8_dynamic": 1.6, "int8_static": 3.0}) == "int8_dynamic"
    int8["int8_static"] = q(-0.009)
    assert ex.choose(int8, {"int8_dynamic": 1.6, "int8_static": 3.0}) == "int8_static"


def test_compare_is_paired():
    y, z = np.array([0, 1] * 20), np.random.default_rng(0).normal(size=40)
    g = np.arange(40) // 2
    assert ex.compare(y, g, z, z, n=50) == {"diff": 0.0, "ci95": [0.0, 0.0]}
    assert ex.compare(y, g, z, z + 5 * y, n=50)["ci95"][0] > 0


def test_read_logits_drops_a_torn_last_line(tmp_path):
    p = tmp_path / "v.csv"
    assert ex.read_logits(str(p)) == {}
    p.write_bytes(b"s,a,1.5\r\ns,b,-2.25\r\ns,c,-0.0")
    assert ex.read_logits(str(p)) == {("s", "a"): 1.5, ("s", "b"): -2.25}
    with open(p, "a", newline="") as f:
        f.write("s,c,3.0\r\n")
    assert ex.read_logits(str(p))["s", "c"] == 3.0


def test_flush_tiny_only_touches_negligible_weights():
    m = ex.Served(net(), MEAN, STD)
    with torch.no_grad():
        m.model[0].weight[0] = 1e-39
        m.model[0].weight[1] = 1e-3
        m.model[1].weight[0] = 0.0
    before = m.model[0].weight.clone()
    assert ex.flush_tiny(m) == before[0].numel()
    assert (m.model[0].weight[0] == 0).all() and torch.equal(m.model[0].weight[1:], before[1:])
    assert ex.flush_tiny(m) == 0


def test_exported_rejects_a_replaced_file(tmp_path):
    p = tmp_path / "model.onnx"
    p.write_bytes(b"a")
    ex.write_json(str(tmp_path / "export.json"), {"files": {"fp32": {"name": "model.onnx", "sha256": ex.sha256(str(p))}}})
    assert list(ex.exported(str(tmp_path))) == ["fp32"]
    p.write_bytes(b"b")
    with pytest.raises(ValueError):
        ex.exported(str(tmp_path))
