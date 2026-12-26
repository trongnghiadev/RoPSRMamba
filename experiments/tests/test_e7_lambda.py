import base64
import io
import json

import pytest

from experiments import e7_lambda as e7

WARM = "REPORT RequestId: 1f-2\tDuration: 700.10 ms\tBilled Duration: 701 ms\tMemory Size: 3008 MB\tMax Memory Used: 1103 MB\t\n"
COLD = "START\nREPORT RequestId: 1f-2\tDuration: 2812.52 ms\tBilled Duration: 3210 ms\tMemory Size: 3008 MB\tMax Memory Used: 372 MB\tInit Duration: 396.93 ms\t\n"


def test_parse_report():
    assert e7.parse_report(WARM) == {"ms": 700.1, "billed_ms": 701, "memory_mb": 3008, "peak_mb": 1103, "init_ms": None}
    cold = e7.parse_report(COLD)
    assert (cold["ms"], cold["billed_ms"], cold["init_ms"]) == (2812.52, 3210, 396.93)
    for bad in ("START\nEND\n", "REPORT RequestId: x\tDuration: 1 ms\n"):
        with pytest.raises(ValueError):
            e7.parse_report(bad)


def test_percentile_is_a_measured_value():
    xs = list(range(100, 0, -1))
    assert (e7.percentile(xs, 50), e7.percentile(xs, 95), e7.percentile([7], 95)) == (50, 95, 7)
    assert e7.percentile([1, 2, 30], 95) == 30


def test_cost_uses_billed_time_and_memory():
    c = e7.cost_per_1000([{"billed_ms": 1000, "memory_mb": 2048}, {"billed_ms": 3000, "memory_mb": 2048}])
    assert c["gb_s_per_image"] == 4
    assert c["usd_per_1000"] == pytest.approx(4000 * 0.0000166667 + 1000 * 0.0000002)
    assert c["images_per_hour_equal_gpu"] * c["usd_per_1000"] / 1000 == pytest.approx(0.8106)


class Client:
    def __init__(self, prob=0.5, error=None, body=None):
        self.prob, self.error, self.body, self.calls = prob, error, body, []

    def invoke(self, **kw):
        self.calls.append(kw)
        body = self.body or {"cold": False, "ms": {"load_models": 0}, "models": [{"id": "a", "prob": self.prob}]}
        r = {"Payload": io.BytesIO(json.dumps(body).encode()), "LogResult": base64.b64encode(WARM.encode()).decode()}
        return {**r, "FunctionError": self.error} if self.error else r


def test_invoke_checks_the_answer():
    ev = {"image_key": "objects/bronze/x.jpg", "models": []}
    c = Client()
    r = e7.invoke(c, ev, {"a": 0.0})
    assert (r["ms"], r["cold"], r["prob_diff"]) == (700.1, False, 0)
    assert c.calls[0]["FunctionName"] == "rop-inference" and c.calls[0]["LogType"] == "Tail"
    for wrong in (Client(prob=0.6), Client(error="Unhandled"), Client(body={"error": "decode_failed", "models": [], "ms": {}, "cold": False})):
        with pytest.raises(RuntimeError):
            e7.invoke(wrong, ev, {"a": 0.0})


def test_run_leaves_room_for_the_api():
    c = Client()
    rows, wall = e7.run(c, [({"image_key": "k", "models": []}, {"a": 0.0})] * 7, 3)
    assert len(rows) == len(c.calls) == 7 and wall > 0
    with pytest.raises(ValueError):
        e7.run(c, [], e7.MAX_PARALLEL + 1)
    s = e7.summary(rows)
    assert (s["n"], s["p50_ms"], s["peak_mb"], s["steps_p50_ms"]) == (7, 700.1, 1103, {"load_models": 0})
