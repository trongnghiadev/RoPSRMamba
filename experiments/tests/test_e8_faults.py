"""Phần của E8 không cần MongoDB, Redis hay Spark: điểm chết, cách so trạng thái, kiểu ảnh hỏng."""
from types import SimpleNamespace

import pytest

from experiments import e8_faults as e8
from experiments import e8_spark


class Dead(Exception):
    pass


def crash(at, when):
    def die(code):
        assert code == e8.DEAD
        raise Dead
    return e8.Crash(at, when, die)


@pytest.mark.parametrize("when, done", [("trước", ["a"]), ("sau", ["a", "b"])])
def test_dies_exactly_around_the_chosen_write(when, done):
    c, out = crash(2, when), []
    write = c.wrap("S3 put", out.append)
    write("a")
    with pytest.raises(Dead):
        write("b")
    assert out == done and c.seen == ["S3 put", "S3 put"]


def test_counting_only_never_dies():
    c = crash(0, "sau")
    for _ in range(5):
        c.wrap("x", lambda: None)()
    assert len(c.seen) == 5


def test_only_mongo_writes_count():
    c = crash(2, "sau")
    ev = lambda name, coll: SimpleNamespace(command_name=name, command={name: coll})      # noqa: E731
    for name in ("find", "insert", "aggregate"):
        c.started(ev(name, "images"))
        c.succeeded(ev(name, "images"))
    assert c.seen == ["MongoDB insert images"]
    c.started(ev("update", "jobs"))
    c.succeeded(ev("find", "jobs"))                               # lệnh đọc trả lời không được tính là đã ghi xong
    with pytest.raises(Dead):
        c.succeeded(ev("update", "jobs"))


def test_difference_sees_duplicates_and_orphans():
    want = {"images": ["a", "b"], "files": {"x": "1"}}
    assert e8.difference(want, want) == []
    assert e8.difference({"images": ["a", "b", "b"], "files": {"x": "1"}}, want) == ["images"]
    assert e8.difference({"images": ["a", "b"], "files": {"x": "1", "y": "2"}}, want) == ["files"]


def test_redis_keys_are_isolated():
    assert e8.prefixed(("DEL", "a", "b"), "p:") == ("DEL", "p:a", "p:b")
    assert e8.prefixed(("EVALSHA", "sha", 1, "k", 60, "done"), "p:") == ("EVALSHA", "sha", 1, "p:k", 60, "done")


def test_damages_all_change_the_file():
    data = bytes(range(256)) * 40
    names = [n for n, _ in e8.damages(data)]
    assert len(set(names)) == len(names) == 10
    assert all(b != data for _, b in e8.damages(data))
    flipped = dict(e8.damages(data))["đổi một bit ở 50%"]
    assert len(flipped) == len(data) and sum(bin(x ^ y).count("1") for x, y in zip(flipped, data)) == 1


def test_judge_tables():
    v1, v2 = {"a": "v1", "b": "v1"}, {"a": "v2", "b": "v1", "c": "v2"}
    judge = e8_spark.judge
    assert judge([("a", "v1"), ("b", "v1")], v1, v2, "iceberg") == ("trước", 0)
    assert judge([("a", "v2"), ("b", "v1"), ("c", "v2")], v1, v2, "iceberg") == ("sau", 0)
    assert judge([("a", "v2"), ("b", "v1")], v1, v2, "iceberg") == ("lẫn lộn", 0)
    assert judge([("a", "v2"), ("a", "v1"), ("b", "v1"), ("c", "v2")], v1, v2, "iceberg")[1] == 1
    old_and_new = [("a", "v1"), ("b", "v1"), ("a", "v2"), ("c", "v2")]                     # nối thêm: bản cũ còn đó, không phải bản trùng
    assert judge(old_and_new, v1, v2, "parquet") == ("sau", 0)
    assert judge(old_and_new + [("c", "v2")], v1, v2, "parquet") == ("sau", 1)


def test_dies_only_once_at_the_exact_write():
    died = []
    c = e8.Crash(2, "trước", died.append)
    for _ in range(4):
        c.before("x")
    assert died == [e8.DEAD]


def test_difference_compares_content_not_size():
    assert e8.difference({"files": {"x": "2"}, "jobs": ["b"]}, {"files": {"x": "1"}, "jobs": ["a"]}) == ["files", "jobs"]


def test_judge_takes_the_newest_version_in_any_order():
    v1, v2 = {"a": "v1"}, {"a": "v2"}
    assert e8_spark.judge([("a", "v1"), ("a", "v2")], v1, v2, "parquet") == ("sau", 0)
    assert e8_spark.judge([("a", "v2"), ("a", "v1")], v1, v2, "parquet") == ("sau", 0)


class FakeLab:
    """Trạng thái lấy lần lượt từ `states`; phần tử cuối dùng mãi."""

    states, root, name = [], "", "n"

    def __init__(self, base, name):
        self.left = list(self.states)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def seed(self, kind):
        return e8.infer_event(["i"])

    def state(self):
        return self.left.pop(0) if len(self.left) > 1 else self.left[0]

    def counted(self):
        return {"done": 1, "failed": 0}


def run_trial(monkeypatch, dies, states, kills=2, retried=()):
    sent, dies = [], list(dies)

    def spawn(kind, root, db_name, event, at=0, when="trước"):
        sent.append(event["Records"][0]["attributes"]["ApproximateReceiveCount"])
        return (True, None) if at and dies.pop(0) else (False, {"seen": ["w"], "result": {"batchItemFailures": list(retried)}})
    monkeypatch.setattr(e8, "spawn", spawn)
    monkeypatch.setattr(e8, "Lab", FakeLab)
    monkeypatch.setattr(FakeLab, "states", states)
    return e8.trial("", "t", "predict", kills, 1, "sau", {"jobs": ["đúng"]}), sent


GOOD, HALF, BAD = {"jobs": ["đúng"]}, {"jobs": ["dở"]}, {"jobs": ["sai"]}


def test_trial_counts_real_deaths(monkeypatch):
    r, sent = run_trial(monkeypatch, [True, True], [HALF, GOOD])
    assert r["deaths"] == 2 and r["wrong"] == [] and r["stable"] and r["half_done"]
    assert sent[:3] == ["1", "2", "3"]                             # số lần nhận tăng như SQS
    r, _ = run_trial(monkeypatch, [True, False], [GOOD])
    assert r["deaths"] == 1 and not r["half_done"]


def test_trial_reports_wrong_and_unstable(monkeypatch):
    assert run_trial(monkeypatch, [True, True], [HALF, BAD])[0]["wrong"] == ["jobs"]
    assert not run_trial(monkeypatch, [True, True], [HALF, GOOD, BAD])[0]["stable"]
    assert not run_trial(monkeypatch, [True, True], [GOOD], retried=["m"])[0]["stable"]


def test_trial_refuses_a_kill_that_never_happened(monkeypatch):
    with pytest.raises(RuntimeError, match="không chết"):
        run_trial(monkeypatch, [False], [GOOD])


@pytest.mark.parametrize("code, dead", [(e8.DEAD, True), (0, False)])
def test_spawn_reads_the_exit_code(monkeypatch, code, dead):
    monkeypatch.setattr(e8.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=code, stdout='log\n{"seen": []}', stderr=""))
    assert e8.spawn("predict", "", "d", {})[0] is dead


def test_spawn_rejects_other_failures(monkeypatch):
    monkeypatch.setattr(e8.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="hỏng"))
    with pytest.raises(RuntimeError, match="hỏng"):
        e8.spawn("predict", "", "d", {})


@pytest.mark.parametrize("code", [0, 1, -15])
def test_spark_job_must_die_by_sigkill(monkeypatch, code):
    monkeypatch.setattr(e8_spark.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(e8_spark.subprocess, "Popen", lambda *a, **k: SimpleNamespace(returncode=code, communicate=lambda: ("", "")))
    with pytest.raises(RuntimeError):
        e8_spark.kill_one(("iceberg", "file", 0))


def test_ingest_storage_writes_are_kill_points(monkeypatch, tmp_path):
    import sys
    from types import ModuleType
    fake = ModuleType("services.ingest.handler")
    fake.handle = lambda ev, s3, images: s3.put_object(Bucket="lake", Key="objects/x", Body=b"1")
    import services.ingest
    monkeypatch.setitem(sys.modules, "services.ingest.handler", fake)
    monkeypatch.setattr(services.ingest, "handler", fake, raising=False)
    c = crash(1, "sau")
    with pytest.raises(Dead):
        e8.handler_for("ingest", str(tmp_path), "rop_e8_test", "", c)({})
    assert c.seen == ["S3 put"] and (tmp_path / "objects/x").read_bytes() == b"1"


class Rows(list):
    find = property(lambda self: lambda: iter(self))


def test_state_keeps_every_table_and_file(tmp_path):
    class Db(dict):
        jobs = property(lambda self: self["jobs"])
    lab = e8.Lab.__new__(e8.Lab)
    lab.root = str(tmp_path)
    lab.db = Db(images=Rows([{"_id": "i"}]), uploads=Rows([{"_id": "u"}]), predictions=Rows([{"_id": 1, "prob": 0.5}, {"_id": 2, "prob": 0.5}]),
                jobs=Rows([{"_id": "j", "status": "done", "updated_at": 5, "results": [{"image_id": "b"}, {"image_id": "a"}]}]))
    (tmp_path / "objects").mkdir()
    (tmp_path / "objects/x.png").write_bytes(b"1")
    s = lab.state()
    assert all(s.values()) and len(s["predictions"]) == 2          # hai bản cùng nội dung vẫn là hai dòng
    assert "updated_at" not in s["jobs"][0] and s["jobs"][0].index('"a"') < s["jobs"][0].index('"b"')
    assert list(s["files"]) == ["objects/x.png"]


def test_trial_refuses_a_death_without_a_kill_point(monkeypatch):
    monkeypatch.setattr(e8, "spawn", lambda *a: (True, None))
    monkeypatch.setattr(e8, "Lab", FakeLab)
    monkeypatch.setattr(FakeLab, "states", [GOOD])
    with pytest.raises(RuntimeError, match="không đặt điểm giết"):
        e8.trial("", "t", "predict", 0, 0, "trước")


@pytest.mark.parametrize("writer, point, early, now", [
    ("iceberg", "file", "metadata/v1.metadata.json", "data/00000-1.parquet"),
    ("iceberg", "commit", "data/00000-1.parquet", "metadata/snap-1.avro"),
    ("parquet", "file", "_SUCCESS", "_temporary/0/_temporary/attempt_1/part-0.parquet"),
    ("parquet", "commit", "_temporary/0/_temporary/attempt_1/part-0.parquet", "part-0.parquet")])
def test_kill_point_watches_the_file_its_label_names(tmp_path, writer, point, early, now):
    import glob
    seen = lambda: glob.glob(f"{tmp_path}/{e8_spark.WATCHED[writer][point]}", recursive=True)      # noqa: E731
    for f in (early, now):
        assert not seen()                                         # tệp của giai đoạn trước chưa làm job chết
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"")
    assert len(seen()) == 1


def test_orphans_are_files_no_snapshot_uses(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    for n in ("a", "b", "c"):
        (tmp_path / f"data/{n}.parquet").write_bytes(b"")
    monkeypatch.setattr(e8_spark, "place", lambda *a: str(tmp_path))
    table = SimpleNamespace(select=lambda c: SimpleNamespace(collect=lambda: [("/w/data/a.parquet",)]))
    assert e8_spark.orphans(SimpleNamespace(table=lambda n: table), ("iceberg", "file", 0)) == 2
