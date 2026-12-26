"""Phần của E13 không cần AWS, MongoDB hay ảnh thật."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from experiments import e13_replay as e

RUN = "e13-1000-20260101t000000"


def line(k, at=0.0, org="org_shenzhen", case="c1", infer=True):
    return {"k": k, "at": at, "org": org, "case_id": case, "source": "shenzhen", "path": f"{k}.png", "infer": infer, "image_id": f"{k:064x}", "format": "png",
            "key": f"landing/source=shenzhen/replay-{RUN}/{k:05d}.png", "staged": f"tmp/e13/{RUN}/{k:05d}.png"}


def item(at, org="org_shenzhen", path="a/b c.PNG"):
    return SimpleNamespace(at=at, org=org, case_id="c", source=org[4:], path=path, infer=True)


def test_rows_keep_the_first_seconds_and_use_their_own_folder():
    pytest.importorskip("PIL")
    from services.ingest.handler import parse_key
    r = e.rows([item(0), item(5, "org_ostrava", "images_stack_without_captions/x.jpg"), item(60)], RUN, 60)
    assert [x["key"] for x in r] == [f"landing/source=shenzhen/replay-{RUN}/00000.png",
                                     f"landing/source=ostrava/images_stack_without_captions/replay-{RUN}/00001.jpg"]
    assert all(parse_key(x["key"]) for x in r)                    # hàm nạp ảnh nhận các key này
    assert all(RUN in x["staged"] and x["staged"].startswith("tmp/") for x in r)


def test_objects_lists_only_this_run():
    pytest.importorskip("PIL")
    got = e.objects(RUN, [line(1)])
    assert got == [f"tmp/e13/{RUN}/00001.png", f"landing/source=shenzhen/replay-{RUN}/00001.png", f"objects/bronze/{1:064x}.png", f"objects/thumbs/{1:064x}.webp"]
    for bad in ({"key": "landing/source=shenzhen/1.png"}, {"staged": "models/x"}, {"image_id": "../x"}):
        with pytest.raises(ValueError):
            e.objects(RUN, [{**line(1), **bad}])
    with pytest.raises(ValueError):
        e.objects("", [line(1)])
    never_sent = {k: v for k, v in line(2).items() if k not in ("image_id", "format")}
    assert e.objects(RUN, [never_sent]) == [never_sent["staged"]]


def test_run_id_matches_the_pattern_cleaning_accepts():
    for speed in (2.5, 100, 1000, 5000.0, 20000, 1e7):
        assert e.RUN.fullmatch(e.run_id(speed)), e.run_id(speed)


def test_busiest_minute():
    assert e.busiest([]) == 0
    assert e.busiest([0, 59.9, 60, 61]) == 3 and e.busiest([0, 60, 120]) == 1


def report(ms, billed, mb=1024, init=""):
    return f"REPORT RequestId: abc\tDuration: {ms} ms\tBilled Duration: {billed} ms\tMemory Size: {mb} MB\tMax Memory Used: 100 MB\t{init}"


def test_usage_and_lambda_summary():
    calls, counts = e.usage([{"timestamp": 10_000, "message": report(2000, 2000, init="Init Duration: 500 ms\t")}, {"timestamp": 11_000, "message": report(2000, 2000)},
                             {"timestamp": 1, "message": '[INFO]\t2026\tabc\t{"counts": {"ok": 3, "retry": 1}}\n'},
                             {"timestamp": 1, "message": '[INFO]\t2026\tabc\t{"counts": {"ok": 2}, "failed_messages": 0}\n'}, {"timestamp": 1, "message": "START"}])
    assert counts == {"ok": 5, "retry": 1} and [(c["start"], c["end"]) for c in calls] == [(8, 10), (9, 11)]
    s = e.lambda_summary(calls, 3)
    assert (s["invocations"], s["peak_concurrency"], s["cold_starts"], s["gb_s"]) == (2, 2, 1, 4.0) and s["mean_concurrency"] == pytest.approx(1.33)
    assert s["usd"] == pytest.approx(4 * e.USD_GB_S + 2 * e.USD_REQUEST)
    assert e.lambda_summary([], 3) is None


def test_summary_uses_one_clock_and_splits_the_latency():
    m = [line(0), line(1, 10.0, case="c2"), line(2, 20.0, case="c2", infer=False)]
    a, b, c = (x["image_id"] for x in m)
    off = 100.0                                                    # máy đo chậm hơn MongoDB 100 giây
    call = {"start": 0, "end": 1, "ms": 1000, "billed_ms": 1000, "memory_mb": 1024, "init_ms": None}
    t = {"sent": {a: 0, b: 10, c: 23}, "seen": {a: 3, b: 14, c: 25}, "posted": {a: 4, b: 16}}
    s = e.summary(m, t, off, {a: 102, b: 112, c: 124}, {a: 107, b: 121}, [(0, {"ingest": 2, "infer": 0}), (5, {"ingest": 1, "infer": 4})],
                  {"ingest": [call], "infer": [call]}, {"ingest": 0, "infer": 0}, {"ingest": 0, "infer": 0})
    lat = s["latency_s"]
    assert (lat["end_to_end"]["n"], lat["end_to_end"]["max"], lat["ingest"]["max"], lat["submit"]["max"], lat["infer"]["max"]) == (2, 11, 4, 2, 5)
    assert (s["images"], s["cases"], s["asked"], s["predicted"], s["missing"], s["not_ingested"]) == (3, 2, 2, 2, 0, 0)
    assert s["queue_max"] == {"ingest": 2, "infer": 4} and s["send_late_max_s"] == 3 and s["send_s"] == 23
    want = 2 * (e.USD_GB_S + e.USD_REQUEST) + 9 * e.USD_PUT + 5 * e.USD_GET + 9 * e.USD_SQS
    assert s["usd"] == pytest.approx(want) and s["usd_per_1000_cases"] == pytest.approx(500 * want)


def test_summary_counts_what_never_arrived():
    m = [line(0), line(1)]
    a, b = (x["image_id"] for x in m)
    t = {"sent": {a: 0, b: 0}, "seen": {a: 2}, "posted": {}}
    s = e.summary(m, t, 0, {a: 1}, {}, [], {"ingest": [], "infer": []}, {"ingest": 1, "infer": 0}, {"ingest": 0, "infer": 0})
    assert (s["not_ingested"], s["missing"], s["predicted"], s["usd"], s["latency_s"]["end_to_end"]) == (1, 2, 0, None, None)


class FakeAws:
    def __init__(self, db, waiting=0, extra=()):
        self.db, self.waiting, self.extra = db, waiting, dict(extra)

    def get_function_configuration(self, FunctionName):
        return {"Environment": {"Variables": {"MONGO_DB": self.db[FunctionName], **self.extra}}, "LastUpdateStatus": "Successful"}

    def get_queue_attributes(self, QueueUrl, AttributeNames):
        return {"Attributes": {AttributeNames[0]: str(self.waiting if QueueUrl.endswith("dlq") else 0), AttributeNames[1]: "0"}}


@pytest.mark.parametrize("db, waiting, error", [({"rop-ingest": e.DB, "rop-inference": e.DB}, 0, None), ({"rop-ingest": e.DB, "rop-inference": e.REAL_DB}, 0, "rop-inference"),
                                                ({"rop-ingest": e.REAL_DB, "rop-inference": e.DB}, 0, "rop-ingest"), ({"rop-ingest": e.DB, "rop-inference": e.DB}, 1, "chưa rỗng")])
def test_check_refuses_the_real_database_and_leftover_messages(db, waiting, error):
    be = object.__new__(e.Aws)
    be.fn = be.sqs = FakeAws(db, waiting)
    be.url = {"ingest": "u/rop-ingest", "infer": "u/rop-inference"}
    if error is None:
        return be.check(e.DB)
    with pytest.raises(SystemExit, match=error):
        be.check(e.DB)


def test_check_refuses_while_drift_is_watched():
    be = object.__new__(e.Aws)
    be.fn = FakeAws({"rop-ingest": e.DB, "rop-inference": e.DB}, extra={"DRIFT_BASELINE": "models/x"})
    with pytest.raises(SystemExit, match="drift"):
        be.check(e.DB)


def test_empty_must_hold_for_a_while(monkeypatch):
    """Số tin SQS báo có thể trễ: rỗng một lần chưa đủ để trả hàm về dữ liệu thật."""
    slept, be = [], object.__new__(e.Aws)
    monkeypatch.setattr(time, "sleep", slept.append)
    late = iter([0, 0, 0, 1])
    be.depth, be.dead = lambda: {"ingest": next(late, 0)}, lambda: {"ingest": 0}
    with pytest.raises(SystemExit, match="chưa rỗng"):
        be.empty(60)
    be.empty(60)
    assert sum(slept) == 30 + 60


def test_collect_refuses_a_run_that_sent_nothing():
    with pytest.raises(SystemExit, match="chưa gửi"):
        e.collect([line(0)], {"sent": {}}, None, None)


def test_logs_need_finished_messages_not_retries(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda _: None)
    reads, text = [], ['{"counts": {"ok": 1, "retry": 1}}', '{"counts": {"ok": 1}}']

    def pages(logGroupName, **_):
        reads.append(logGroupName)
        n = 1 if len(reads) <= 2 else 2                            # vòng đầu mới có một ảnh xong và một lần giao lại
        return [{"events": [{"timestamp": 1000, "message": m} for m in text[:n]]}]
    be = object.__new__(e.Aws)
    be.logs = SimpleNamespace(get_paginator=lambda _: SimpleNamespace(paginate=pages))
    assert be.calls(0, 1, {"ingest": 2, "infer": 2})[1] is True and len(reads) == 6      # đủ ở vòng hai, đọc thêm vòng ba
    assert be.calls(0, 1, {"ingest": 3, "infer": 2})[1] is False


def test_aws_commands_do_not_fall_back_to_the_local_database(monkeypatch):
    for uri in ("", "mongodb://localhost:27017"):
        monkeypatch.setenv("MONGO_URI", uri)
        with pytest.raises(SystemExit, match="MONGO_URI"):
            e.atlas()


class World:
    """Ảnh vào MongoDB ngay khi gửi, job xong sau lần hỏi thứ hai."""

    def __init__(self, fail=False):
        self.stored, self.posts, self.asked, self.fail, self.lock = set(), [], 0, fail, threading.Lock()
        self.images, self.jobs = SimpleNamespace(find=self.find), SimpleNamespace(count_documents=self.count)

    def send(self, r):
        self.stored.add(r["image_id"])

    def depth(self):
        if self.fail:
            raise RuntimeError("SQS lỗi")
        return {"ingest": 0, "infer": 0}

    def find(self, q, _):
        return [{"_id": i} for i in q["_id"]["$in"] if i in self.stored]

    def count(self, _):
        self.asked += 1
        return self.asked < 2

    def post(self, org, ids):
        with self.lock:
            self.posts.append((org, list(ids)))
            return f"job{len(self.posts)}"


def test_player_sends_every_image_once_in_small_requests():
    w = World()
    m = [line(k, at=0.01 * k, org="org_a" if k % 2 else "org_b", infer=k != 7) for k in range(50)]
    p = e.Player(m, w, w, w.post, every=0.05, poll=0.05)
    p.run(drain=10)
    ids = [i for _, x in w.posts for i in x]
    assert sorted(ids) == sorted(r["image_id"] for r in m if r["infer"]) and len(p.sent) == len(p.seen) == 50 and set(p.jobs) == set(p.posted) == set(ids)
    assert all(p.sent[i] <= p.seen[i] <= p.posted[i] for i in ids)
    assert max(len(x) for _, x in w.posts) <= 20 and p.depth
    owner = {r["image_id"]: r["org"] for r in m}
    assert all(owner[i] == org for org, x in w.posts for i in x)


def test_player_stops_when_a_part_fails():
    w = World(fail=True)
    t = time.time()
    with pytest.raises(RuntimeError, match="SQS lỗi"):
        e.Player([line(0), line(1, at=60.0)], w, w, w.post, every=0.05, poll=0.05).run(drain=60)
    assert time.time() - t < 10


@pytest.mark.parametrize("broken", ["play", "collect"])
def test_times_are_saved_before_anything_can_fail(tmp_path, monkeypatch, broken):
    """Lần chạy trên AWS tốn tiền: hỏng lúc gửi hay lúc đọc nhật ký thì mốc giờ và manifest vẫn còn trên đĩa."""
    w = World(fail=broken == "play")
    w.name, w.client = "x", {e.REAL_DB: SimpleNamespace(images=SimpleNamespace(count_documents=lambda *a, **k: 0))}
    w.check = lambda name: None
    monkeypatch.setattr(e, "OUT", str(tmp_path))
    monkeypatch.setattr(e, "stage", lambda *a: None)
    monkeypatch.setattr(e, "clock_offset", lambda db: 0.0)
    if broken == "collect":
        monkeypatch.setattr(e, "collect", lambda *a: (_ for _ in ()).throw(RuntimeError("hết hạn khóa")))
    with pytest.raises(RuntimeError):
        e.execute([line(0)], RUN, w, w, w.post, "raw", {"speed": 1}, drain=5)
    raw = e.load(f"{RUN}.raw")
    assert raw["speed"] == 1 and raw["end"] >= raw["start"] and e.load(f"{RUN}.manifest") == [line(0)]
    assert broken == "play" or set(raw["sent"]) == set(raw["posted"]) == {line(0)["image_id"]}


def test_clean_only_counts_without_the_flag(tmp_path, monkeypatch, capsys):
    pytest.importorskip("PIL")
    boto3, pymongo = pytest.importorskip("boto3"), pytest.importorskip("pymongo")
    (tmp_path / f"{RUN}.manifest.json").write_text(json.dumps([line(1)]), encoding="utf-8")
    calls, clash, waiting = [], [0], ["0"]
    monkeypatch.setattr(time, "sleep", lambda _: None)

    class Coll:
        def __init__(self, name):
            self.name = name

        def count_documents(self, q, limit=0):
            return clash[0] if self.name == e.REAL_DB else 1

        def delete_many(self, q):
            calls.append((self.name, q))
            return SimpleNamespace(deleted_count=1)

    class Client:
        def __init__(self, *a, **k):
            pass

        def __getitem__(self, name):
            return SimpleNamespace(images=Coll(name), predictions=Coll(name), jobs=Coll(name))
    monkeypatch.setattr(e, "OUT", str(tmp_path))
    monkeypatch.setenv("MONGO_URI", "mongodb+srv://x")
    monkeypatch.setattr(pymongo, "MongoClient", Client)
    monkeypatch.setattr(boto3, "client", lambda *_, **__: SimpleNamespace(
        delete_objects=lambda Bucket, Delete: calls.append((Bucket, len(Delete["Objects"]))) or {}, get_queue_url=lambda QueueName: {"QueueUrl": QueueName},
        get_queue_attributes=lambda QueueUrl, AttributeNames: {"Attributes": {AttributeNames[0]: waiting[0]}}))
    base = ["clean", "--bucket", "b", "--run", RUN]
    e.main(base)
    assert calls == [] and "chưa xóa gì" in capsys.readouterr().out
    e.main([*base, "--delete"])
    assert calls[0] == ("b", 4) and [c[0] for c in calls[1:]] == [e.DB] * 3
    calls.clear()
    clash[0] = 1
    with pytest.raises(SystemExit, match="không xóa gì"):
        e.main([*base, "--delete"])
    assert calls == []
    clash[0], waiting[0] = 0, "1"
    with pytest.raises(SystemExit, match="chưa rỗng"):
        e.main([*base, "--delete"])
    assert calls == []
