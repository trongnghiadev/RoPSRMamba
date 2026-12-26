import base64
import io
import json
import threading
import time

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
    assert e7.invoke(Client(body={"cold": True, "ms": {}, "models": [{"id": "a", "prob": 0.5}]}), {"image_key": "k", "models": []}, {"a": 0.0})["cold"]
    rows, wall = e7.run(c, [({"image_key": "k", "models": []}, {"a": 0.0})] * 7, 3)
    assert len(rows) == len(c.calls) == 7 and wall > 0
    with pytest.raises(ValueError):
        e7.run(c, [], e7.MAX_PARALLEL + 1)
    s = e7.summary(rows)
    assert (s["n"], s["p50_ms"], s["peak_mb"], s["steps_p50_ms"]) == (7, 700.1, 1103, {"load_models": 0})


def test_worst_model_decides():
    body = {"cold": False, "ms": {"load_models": 0}, "models": [{"id": "a", "prob": 0.5}, {"id": "b", "prob": 0.9}]}
    with pytest.raises(RuntimeError):
        e7.invoke(Client(body=body), {"image_key": "k", "models": []}, {"a": 0.0, "b": 0.0})


def row(ms, init=None, cold=False):
    return {"ms": ms, "billed_ms": ms, "memory_mb": 1024, "peak_mb": 10, "init_ms": init, "cold": cold, "steps": {"m": ms}, "prob_diff": 0}


def test_summary_tail():
    s = e7.summary([row(ms) for ms in range(1, 101)])
    assert (s["p50_ms"], s["p95_ms"], s["max_ms"]) == (50, 95, 100)


def test_run_parallel_is_what_was_asked():
    lock, state = threading.Lock(), {"now": 0, "top": 0}

    class Slow(Client):
        def invoke(self, **kw):
            with lock:
                state["now"] += 1
                state["top"] = max(state["top"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return super().invoke(**kw)

    e7.run(Slow(), [({"image_key": "k", "models": []}, {"a": 0.0})] * 9, 3)
    assert state["top"] == 3


@pytest.fixture
def lab(monkeypatch, tmp_path):
    """Thay phần gọi Lambda bằng các dòng đo cho sẵn; `calls` giữ số lời gọi cùng lúc."""
    calls = []

    def setup(rows, wall=30.0):
        def run(client, ev, parallel):
            calls.append((len(ev), parallel))
            return [dict(r) for r in rows[:len(ev)]], wall
        monkeypatch.setattr(e7, "OUT", str(tmp_path))
        monkeypatch.setattr(e7, "events", lambda lake, n, models=None: [None] * n)
        monkeypatch.setattr(e7, "run", run)
        return calls, lambda: json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    return setup


def test_cold_keeps_only_cold_starts(lab, capsys):
    calls, saved = lab([row(100, 400, True), row(1), row(200, 400, True), row(1), row(1)])
    e7.measure(None, "cold", "lake")
    assert calls == [(5, 5)] and [r["ms"] for r in saved()["rows"]] == [100, 200]
    e7.report()
    assert "2 lần, p50 500 ms, p95 600 ms" in capsys.readouterr().out


def test_warm_drops_cold_starts(lab):
    calls, saved = lab([row(9000, 400, True)] + [row(10)] * 99)
    e7.measure(None, "warm", "lake")
    assert calls == [(1, 1), (100, 1), (1, 1), (30, 1)]
    assert saved()["summary"]["DenseNet-121"]["n"] == 99 and saved()["summary"]["DenseNet-121"]["max_ms"] == 10


def test_load_rate_and_cold_count(lab, capsys):
    calls, saved = lab([row(10, 400, True)] + [row(10)] * 59)
    e7.measure(None, "load", "lake", 60)
    s = saved()["summary"]["60 ảnh"]
    assert calls == [(60, 3)] and s["images_per_min"] == 120 and s["cold"] == 1
    e7.report()
    assert "120 ảnh/phút, 1 lần nguội" in capsys.readouterr().out
    with pytest.raises(RuntimeError):
        e7.measure(None, "load", "lake", 61)
