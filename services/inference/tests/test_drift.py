"""Bộ đếm drift trong Redis: khớp Detector, giao trùng, chạy song song, Redis lỗi. Số đo sinh ngẫu nhiên, Redis thật."""
import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
import redis

from services.api.app.cache import Cache
from services.inference import drift, handler, live, worker
from services.inference.drift import Monitor
from services.inference.tests.fixtures import add_image, add_model, fundus
from services.inference.tests.test_worker import Infer, base, db, job, msg  # noqa: F401
from spark.drift.online import Detector, build_reference, resolution
from spark.qc.measure import QC_VERSION

URL = os.environ.get("REDIS_TEST_URL", "redis://localhost:6379/15")
RNG = np.random.default_rng(0)
W = 20


def rows(n, shift=0.0, size=(640, 480), rng=RNG):
    return [{"width": size[0], "height": size[1], "brightness": float(b), "blur_lapvar": float(v)}
            for b, v in zip(rng.normal(80 + shift, 10, n), rng.normal(50, 5, n))]


TRAIN = rows(1000, rng=np.random.default_rng(1))
REF = build_reference({"brightness": [r["brightness"] for r in TRAIN], "blur_lapvar": [r["blur_lapvar"] for r in TRAIN], "resolution": ["640x480"] * 1000})
THR = {"brightness": 1.2, "blur_lapvar": 1.2, "resolution": 0.2}
BASE = {"qc_version": QC_VERSION, "window": W, "consecutive": 2, "orgs": {"o": {"reference": REF, "thresholds": THR}}}

KEY = Monitor(None, BASE).orgs["o"][3]


@pytest.fixture
def cache():
    c = Cache(URL, timeout=2)
    try:
        c.r.ping()
    except redis.RedisError:
        pytest.skip("không có Redis")
    for k in c.r.scan_iter("drift:*"):
        c.r.delete(k)
    yield c
    for k in c.r.scan_iter("drift:*"):
        c.r.delete(k)


def feed(m, data, start=0, org="o"):
    return [m.observe(org, f"i{start + k}", r) for k, r in enumerate(data)]


def test_same_result_as_the_detector(cache):
    """Luồng bình thường, đổi độ sáng, đổi cỡ ảnh, rồi trở lại: cảnh báo và PSI trùng Detector sau mỗi cửa sổ."""
    m, det, now, seen = Monitor(cache, BASE), Detector(REF, THR, W, 2), [], set()
    stream = rows(5 * W) + rows(4 * W, 40) + rows(3 * W, size=(1240, 1240)) + rows(4 * W)
    for k, r in enumerate(stream):
        out = det.add({**r, "resolution": resolution(r["width"], r["height"])})
        got = m.observe("o", f"i{k}", r)
        if out:
            now = sorted(out["alert"])
            psi = json.loads(cache.r.hget(KEY, "psi"))
            assert psi == pytest.approx(out["psi"], rel=1e-9)
        assert got == now
        seen.add(tuple(got))
    assert {(), ("brightness",), ("resolution",)} <= seen and got == []


def test_redelivery_counts_once(cache):
    m = Monitor(cache, BASE)
    data = rows(W - 1)
    feed(m, data)
    feed(m, data)
    assert cache.r.hget(KEY, "n") == str(W - 1) and cache.r.hget(KEY, "windows") is None


def test_parallel_functions_lose_nothing(cache):
    data = rows(10 * W + 7, 40)
    ms = [Monitor(Cache(URL, timeout=5), BASE) for _ in range(4)]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda k: ms[k % 4].observe("o", f"i{k // 2}", data[k // 2]), range(2 * len(data))))     # mỗi ảnh giao hai lần
    s = cache.r.hgetall(KEY)
    assert (s["windows"], s["n"], s["alert"]) == ("10", "7", '{"brightness":true}')
    for f in THR:
        assert sum(int(v) for k, v in s.items() if k.startswith(f"c:{f}:")) == 7


def test_units_are_separate(cache):
    b = copy.deepcopy(BASE)
    b["orgs"]["p"] = b["orgs"]["o"]
    m = Monitor(cache, b)
    assert feed(m, rows(2 * W, 40))[-1] == ["brightness"]
    assert feed(m, rows(2 * W), org="p")[-1] == []
    assert m.observe("chua_co_moc", "x", TRAIN[0]) is None and m.observe("o", "x", None) is None


def test_each_baseline_has_its_own_counters(cache):
    """Hai phiên bản hàm chạy xen nhau lúc deploy: không xóa số đếm của nhau."""
    b = copy.deepcopy(BASE)
    b["orgs"]["o"]["reference"]["brightness"]["edges"][0] -= 1              # chỉ ngưỡng ô đổi, số đếm giữ nguyên
    old, new = Monitor(cache, BASE), Monitor(cache, b)
    feed(old, rows(2 * W, 40))
    assert new.observe("o", "moi", TRAIN[0]) == [] and old.observe("o", "moi", TRAIN[0]) == ["brightness"]
    assert cache.r.hget(KEY, "n") == cache.r.hget(new.orgs["o"][3], "n") == "1"


def test_history_for_the_dashboard(cache, monkeypatch):
    """Mỗi cửa sổ đóng xong có một dòng: PSI, đặc trưng đang báo, số đếm khớp đúng số ảnh, giờ đầu và giờ cuối."""
    assert live.drift(cache, "o") == {"watched": False}
    clock = [0]
    monkeypatch.setattr(drift.time, "time", lambda: clock[0])
    m, det, want = Monitor(cache, BASE), Detector(REF, THR, W, 2), []
    for k, r in enumerate(rows(2 * W) + rows(2 * W, 40) + rows(3)):
        clock[0] = 1001 + k
        m.observe("o", f"i{k}", r)
        want += filter(None, [det.add({**r, "resolution": resolution(r["width"], r["height"])})])
    d = live.drift(cache, "o")
    assert [w["psi"] for w in d["windows"]] == [pytest.approx(x["psi"], rel=1e-9) for x in want]
    assert [w["alert"] for w in d["windows"]] == [x["alert"] for x in want] == [[], [], [], ["brightness"]] and d["alert"] == ["brightness"]
    assert [(w["from"], w["to"]) for w in d["windows"]] == [(1001 + i * W, 1000 + (i + 1) * W) for i in range(4)]
    assert all(sum(c) == W for w in d["windows"] for c in w["counts"].values())
    assert (d["watched"], d["window"], d["consecutive"], d["images"], d["closed"]) == (True, W, 2, 3, 4)
    assert (d["since"], d["last"]) == (1001 + 4 * W, 1003 + 4 * W)
    assert d["features"]["resolution"] == {**REF["resolution"], "threshold": 0.2} and d["features"]["brightness"]["edges"] == REF["brightness"]["edges"]


def test_history_is_bounded(cache, monkeypatch):
    monkeypatch.setattr(drift, "HISTORY", 2)
    m = Monitor(cache, BASE)
    feed(m, rows(3 * W))
    d = live.drift(cache, "o")
    assert len(d["windows"]) == 2 and d["closed"] == 3 and (d["images"], d["since"]) == (0, None)
    assert 0 < cache.r.ttl(KEY + ":windows") <= drift.STATE_TTL and cache.r.ttl(live.drift_key("o")) > 0
    b = copy.deepcopy(BASE)
    b["orgs"]["o"]["reference"]["brightness"]["edges"][0] -= 1
    feed(Monitor(cache, b), rows(1))                                       # mốc mới: lịch sử bắt đầu lại, không trộn hai mốc
    assert live.drift(cache, "o")["windows"] == []


def test_history_lives_as_long_as_images_keep_coming(cache):
    m = Monitor(cache, BASE)
    feed(m, rows(W))
    cache.r.expire(KEY + ":windows", 5)
    feed(m, rows(1), start=1000)                                           # ảnh mới, chưa đóng cửa sổ
    assert cache.r.ttl(KEY + ":windows") > 1000


def test_unmeasured_feature_is_unknown_not_zero(cache):
    m = Monitor(cache, BASE)
    ref, features, cfg, key = m.orgs["o"]
    for i in range(W):                                                     # độ sáng chỉ đo được ở dưới nửa cửa sổ
        bins = {"resolution": 0, **({"brightness": 0} if i < W // 2 - 1 else {})}
        cache.script(drift.LUA, [key, f"{key}:seen:{i}", f"{key}:windows", live.drift_key("o")], [cfg, json.dumps(bins), 60, 60, 1, 5])
    w = live.drift(cache, "o")["windows"][0]
    assert w["psi"]["brightness"] is None and w["psi"]["blur_lapvar"] is None and w["psi"]["resolution"] < 0.2
    assert sum(w["counts"]["brightness"]) == W // 2 - 1 and sum(w["counts"]["blur_lapvar"]) == 0


def test_dashboard_tells_redis_down_from_no_data(cache):
    assert live.drift(Cache("redis://localhost:1/0"), "o") is None and live.drift(Cache(""), "o") is None
    cache.r.set(live.drift_key("o"), "drift:{o}:het-han")                  # trạng thái hết hạn trước con trỏ
    assert live.drift(cache, "o") == {"watched": False}


def test_state_expires(cache):
    feed(Monitor(cache, BASE), rows(1))
    assert cache.r.ttl(KEY) > 0 and cache.r.ttl(KEY + ":seen:i0") > 0


def test_log_only_when_the_alert_changes(cache, caplog):
    with caplog.at_level("WARNING", logger="inference"):
        m = Monitor(cache, BASE)
        feed(m, rows(5 * W, 40))
        feed(m, rows(W), start=1000)
    assert [json.loads(r.message)["drift"] for r in caplog.records] == ["alert", "clear"]


def test_one_notice_when_the_alert_starts_and_one_when_it_ends(cache):
    sent = []
    m = Monitor(cache, BASE, lambda *a: sent.append(a))
    feed(m, rows(5 * W) + rows(4 * W, 40) + rows(3 * W))
    assert [s for s, _ in sent] == ["[ROP] Drift alert: o", "[ROP] Drift cleared: o"]
    psi = float(sent[0][1].split("độ sáng: PSI ")[1].split(",")[0])
    assert psi > 1.2 and "ngưỡng 1.20" in sent[0][1] and "độ nét" not in sent[0][1]
    assert "Đã hết báo: độ sáng." in sent[1][1] and "vượt ngưỡng" not in sent[1][1]
    feed(m, rows(4 * W, 40), start=5 * W)                                    # tin giao lại: ảnh đã đếm, không gửi nữa
    assert len(sent) == 2 and not any(f"i{k}" in t for _, t in sent for k in range(12 * W))


def test_notice_names_what_started_and_what_ended(cache):
    sent = []
    m = Monitor(cache, BASE, lambda *a: sent.append(a))
    big = (1240, 1240)
    feed(m, rows(2 * W, 40) + rows(2 * W, 40, big) + rows(W, 0, big) + rows(2 * W) + rows(2 * W, 40) + rows(W, 0, big))
    assert [s.split()[2] for s, _ in sent] == ["alert:", "changed:", "changed:", "cleared:", "alert:", "cleared:"]
    assert "cỡ ảnh: PSI" in sent[1][1] and "Đã hết báo" not in sent[1][1]
    assert "cỡ ảnh: PSI" in sent[2][1] and "Đã hết báo: độ sáng." in sent[2][1]
    assert "sẽ báo lại" in sent[5][1] and "cỡ ảnh: PSI" in sent[5][1]      # hết độ sáng nhưng cỡ ảnh vừa bắt đầu lệch


def test_failed_notice_keeps_the_flag_and_is_sent_later(cache, caplog, monkeypatch):
    clock, tries = [1000], []
    monkeypatch.setattr(drift.time, "time", lambda: clock[0])

    def publish(*a):
        tries.append(a)
        if len(tries) == 1:
            raise OSError("SNS lỗi")
    m = Monitor(cache, BASE, publish)
    out = feed(m, rows(3 * W, 40))
    assert out[2 * W - 1:] == [["brightness"]] * (W + 1) and "không gửi được thông báo drift" in caplog.text
    assert len(tries) == 1                                                   # chưa hết RETRY: không gửi dồn ở từng ảnh
    clock[0] += drift.RETRY
    feed(m, rows(W, 40), start=3 * W)
    assert [t[0] for t in tries] == ["[ROP] Drift alert: o"] * 2


def test_lost_reply_does_not_lose_the_notice(cache, monkeypatch):
    """Script đã chạy trong Redis nhưng phản hồi về trễ: hàm không biết trạng thái vừa đổi."""
    clock, sent, real = [1000], [], cache.script
    monkeypatch.setattr(drift.time, "time", lambda: clock[0])
    m = Monitor(cache, BASE, lambda *a: sent.append(a))
    feed(m, rows(2 * W - 1, 40))
    monkeypatch.setattr(cache, "script", lambda *a: real(*a) and None)
    assert feed(m, rows(1, 40), start=2 * W - 1) == [None]
    monkeypatch.setattr(cache, "script", real)
    clock[0] += drift.RETRY
    assert feed(m, rows(1, 40), start=2 * W) == [["brightness"]] and len(sent) == 1


@pytest.mark.parametrize("first, then, want", [([(W, 40)] * 2, (W, 0), "cleared:"), ([(W, 40)] * 2 + [(W, 0)], (2 * W, 40), "alert:")])
def test_unconfirmed_notice_is_followed_by_the_current_state(cache, monkeypatch, caplog, first, then, want):
    """SNS nhận tin nhưng Redis chưa kịp ghi `told`, rồi trạng thái quay về như trước: người nhận vẫn phải biết trạng thái cuối."""
    sent, real, down = [], cache.script, [False]
    monkeypatch.setattr(cache, "script", lambda lua, *a: None if lua == drift.TOLD and down[0] else real(lua, *a))
    m, k = Monitor(cache, BASE, lambda *a: sent.append(a)), 0
    for j, (n, shift) in enumerate([*first, then]):
        down[0] = j == len(first) - 1                                        # chỉ hỏng ở lần báo ngay trước khi trạng thái quay lại
        feed(m, rows(n, shift), start=k)
        k += n
    assert "có thể gửi trùng" in caplog.text
    assert sent[-1][0].split()[2] == want and sent[-2][0].split()[2] != want
    assert cache.r.hget(KEY, "trying") is None


def test_failed_correction_is_retried(cache, monkeypatch):
    """Tin "hết" không chắc đã tới, tin "báo lại" thì hỏng: trạng thái trùng `told` nhưng vẫn phải gửi lại."""
    clock, sent, real, mode = [1000], [], cache.script, ["ok"]
    monkeypatch.setattr(drift.time, "time", lambda: clock[0])
    monkeypatch.setattr(cache, "script", lambda lua, *a: None if lua == drift.TOLD and mode[0] == "told lỗi" else real(lua, *a))

    def publish(*a):
        if mode[0] == "sns lỗi":
            raise OSError
        sent.append(a[0].split()[2])
    m = Monitor(cache, BASE, publish)
    feed(m, rows(2 * W, 40))
    mode[0] = "told lỗi"
    feed(m, rows(W), start=100)
    mode[0] = "sns lỗi"
    feed(m, rows(2 * W, 40), start=200)
    assert sent == ["alert:", "cleared:"]
    mode[0], clock[0] = "ok", clock[0] + drift.RETRY
    feed(m, rows(2, 40), start=300)
    assert sent == ["alert:", "cleared:", "alert:"]


def test_parallel_functions_send_one_notice(cache):
    sent = []
    ms = [Monitor(Cache(URL, timeout=5), BASE, lambda *a: sent.append(a)) for _ in range(4)]
    data = rows(3 * W, 40)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda k: ms[k % 4].observe("o", f"i{k}", data[k]), range(3 * W)))
    assert len(sent) == 1


def test_told_does_not_revive_an_expired_state(cache):
    cache.script(drift.TOLD, [KEY], ["{}"])
    assert not cache.r.exists(KEY)


@pytest.mark.parametrize("broken", [False, True])
def test_lambda_sends_notices_to_the_configured_topic(cache, monkeypatch, broken):
    import boto3
    calls = []

    class Sns:
        def publish(self, **k):
            calls.append(k)

    def client(name, config):
        if broken:
            raise RuntimeError("thiếu region")
        assert name == "sns" and (config.connect_timeout, config.read_timeout, config.retries) == (2, 3, {"total_max_attempts": 1})
        return Sns()
    monkeypatch.setattr(boto3, "client", client)
    monkeypatch.setenv("DRIFT_BASELINE", "b.json")
    monkeypatch.setenv("ALERT_TOPIC_ARN", "arn:aws:sns:x:1:t")
    m = handler.monitor(cache, lambda key: json.dumps(BASE))
    assert feed(m, rows(2 * W, 40))[-1] == ["brightness"]                    # client SNS lỗi vẫn phải theo dõi được drift
    assert [(c["TopicArn"], c["Subject"]) for c in calls] == ([] if broken else [("arn:aws:sns:x:1:t", "[ROP] Drift alert: o")])
    monkeypatch.delenv("ALERT_TOPIC_ARN")
    assert handler.notifier() is None


def test_redis_down_is_not_an_alert():
    assert Monitor(Cache("redis://localhost:1/0"), BASE).observe("o", "a", TRAIN[0]) is None
    assert Monitor(Cache(""), BASE).observe("o", "a", TRAIN[0]) is None


def test_broken_state_is_reported_without_breaking_the_cache(cache):
    cache.r.set(KEY, "khong phai hash")
    with pytest.raises(redis.ResponseError):
        Monitor(cache, BASE).observe("o", "a", TRAIN[0])
    assert cache.usable


def test_bad_bins_are_refused():
    b = copy.deepcopy(BASE)
    b["orgs"]["o"]["reference"]["brightness"]["counts"].pop()
    with pytest.raises(ValueError):
        Monitor(None, b)


def test_monitoring_error_does_not_block_the_prediction(db, cache):  # noqa: F811
    job(db, "a")
    cache.r.set(KEY, "khong phai hash")
    assert not worker.handle({"Records": [msg("a")]}, db, cache, Infer(qc=TRAIN[0]), drift=Monitor(cache, BASE))["batchItemFailures"]
    assert db.predictions.find_one()["flags"] == []


def test_other_qc_version_is_refused():
    with pytest.raises(ValueError):
        Monitor(None, {**BASE, "qc_version": "qc-khac"})


class Fixed:
    def __init__(self, out):
        self.out, self.calls = out, []

    def observe(self, *a):
        self.calls.append(a)
        return self.out


@pytest.mark.parametrize("out, flags", [(["brightness"], ["drift"]), ([], []), (None, [])])
def test_prediction_is_flagged(db, cache, out, flags):  # noqa: F811
    job(db, "a")
    d, qc = Fixed(out), {"width": 1}
    for n in (1, 2):                                                       # giao lại: đã có dự đoán nên không quan sát nữa
        assert not worker.handle({"Records": [msg("a", n)]}, db, cache, Infer(qc=qc), drift=d)["batchItemFailures"]
    p = db.predictions.find_one()
    assert (p["flags"], p["low_confidence"]) == (flags, bool(flags)) and d.calls == [("o", "a", qc)]


def test_failed_write_does_not_count_twice(db, cache, monkeypatch):  # noqa: F811
    job(db, "a")
    m, real = Monitor(cache, BASE), worker.now
    left = [1]

    def now():                                                             # `now` gọi ngay sau khi đếm, trước khi ghi dự đoán
        if left:
            left.pop()
            raise RuntimeError("đứt giữa chừng")
        return real()
    monkeypatch.setattr(worker, "now", now)
    inf = Infer(qc=TRAIN[0])
    assert worker.handle({"Records": [msg("a")]}, db, cache, inf, drift=m)["batchItemFailures"]
    assert not worker.handle({"Records": [msg("a", 2)]}, db, cache, inf, drift=m)["batchItemFailures"]
    assert db.predictions.count_documents({}) == 1 and cache.r.hget(KEY, "n") == "1"


def test_measured_on_the_original_image(tmp_path):
    from services.inference.models import DirStore, Models
    from spark.preprocess.transform import PREPROCESS_VERSION
    from spark.qc.measure import measure
    lake = str(tmp_path)
    data = fundus()
    out = handler.infer({"image_key": add_image(lake, data), "models": [add_model(lake)]}, Models(DirStore(lake), PREPROCESS_VERSION, str(tmp_path / "c"), 1))
    want = measure(data)
    assert out["qc"] == {k: want[k] for k in ("width", "height", "brightness", "blur_lapvar")} and out["qc"]["width"] == 640


def test_bad_baseline_only_turns_monitoring_off(tmp_path, monkeypatch):
    from services.inference.models import DirStore
    read = DirStore(str(tmp_path)).read
    monkeypatch.delenv("DRIFT_BASELINE", raising=False)
    assert handler.monitor(None, read) is None
    monkeypatch.setenv("DRIFT_BASELINE", "b.json")
    assert handler.monitor(None, read) is None                            # chưa có tệp
    (tmp_path / "b.json").write_text(json.dumps(BASE), encoding="utf-8")
    assert handler.monitor(None, read).orgs.keys() == {"o"}



def test_lambda_uses_the_baseline(db, cache, tmp_path, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    from services.inference.models import DirStore
    (tmp_path / "b.json").write_text(json.dumps(BASE), encoding="utf-8")
    monkeypatch.setenv("DRIFT_BASELINE", "b.json")
    monkeypatch.setattr(worker, "connect", lambda: db)
    monkeypatch.setattr(worker, "connect_cache", lambda: cache)
    monkeypatch.setattr(handler, "runtime", lambda: SimpleNamespace(store=DirStore(str(tmp_path))))
    monkeypatch.setattr(handler, "infer", lambda e, m: Infer(qc=TRAIN[0])(e))
    for name in ("_db", "_cache", "_drift"):
        monkeypatch.setattr(handler, name, None)
    job(db, "ab")
    monkeypatch.setattr(handler, "_drift_retry", 0.0)
    (tmp_path / "b.json").rename(tmp_path / "cho")                         # lỗi đọc tạm thời
    assert handler.lambda_handler({"Records": [msg("a")]}, None) == {"batchItemFailures": []}
    (tmp_path / "cho").rename(tmp_path / "b.json")
    monkeypatch.setattr(handler, "_drift_retry", 0.0)                      # hết thời gian chờ
    assert handler.lambda_handler({"Records": [msg("b")]}, None) == {"batchItemFailures": []}
    assert cache.r.hget(KEY, "n") == "1"
