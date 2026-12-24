"""Lịch phát lại, tệp sự cố, hàng đợi trong bộ nhớ. Không cần dịch vụ nào."""
import io
import threading

import cv2
import numpy as np
import pytest
from PIL import Image

from services.ingest import imaging
from services.ropctl.files import FolderS3, damage, mark
from services.ropctl.plan import DAY, schedule, with_incident
from services.ropctl.queues import LocalQueue


def case(i, org, day):
    return {"_id": i, "org_id": org, "exam_date": f"20{day}"}


def image(i, case_id, org, device="A", status="ingested"):
    return {"_id": i, "case_id": case_id, "org_id": org, "device": device, "status": status, "source": org[4:], "source_path": f"{i}.jpg"}


CASES = [case("c1", "org_x", "20-01-01"), case("c2", "org_x", "24-05-01"), case("c3", "org_y", "10-01-01")]
IMAGES = [image("b", "c1", "org_x"), image("a", "c1", "org_x"), image("c", "c2", "org_x", "B"), image("d", "c3", "org_y"),
          image("e", "c2", "org_x", status="excluded")]


def test_order_and_idle_days():
    s = schedule(CASES, IMAGES, ["org_x", "org_y"], speed=1)
    x = [i for i in s if i.org == "org_x"]
    assert [i.path for i in x] == ["a.jpg", "b.jpg", "c.jpg"] and x[1].at - x[0].at == 20
    assert x[0].at < DAY <= x[2].at < 2 * DAY                    # bốn năm trống giữa hai ca không còn
    assert next(i for i in s if i.org == "org_y").at < DAY and s == sorted(s, key=lambda i: i.at)
    fast = schedule(CASES, IMAGES, ["org_x", "org_y"], speed=100)
    assert [i.at for i in fast] == pytest.approx([i.at / 100 for i in s])
    assert s == schedule(CASES[::-1], IMAGES[::-1], ["org_x", "org_y"], speed=1)


def test_filters():
    assert [i.path for i in schedule(CASES, IMAGES, ["org_x"], 1, device={"org_x": "B"})] == ["c.jpg"]
    assert len(schedule(CASES, IMAGES, ["org_x", "org_y"], 1, limit=1)) == 2
    late = schedule(CASES, IMAGES, ["org_x", "org_y"], 1, since={"org_x": "2024-05-01"})      # đúng ngày thì giữ, đơn vị khác không đổi
    assert {i.path for i in late} == {"c.jpg", "d.jpg"} and all(i.at < DAY for i in late)
    many = [image(str(k), "c1", "org_x") for k in range(2000)]
    assert 340 < sum(i.infer for i in schedule(CASES, many, ["org_x"], 1, sample=0.2)) < 460
    assert all(i.infer for i in schedule(CASES, many, ["org_x"], 1))


def test_camera_incident_replaces_from_the_given_image():
    s = schedule(CASES, [image(f"{k:03d}", "c1", "org_x") for k in range(9)] + IMAGES[3:4], ["org_x", "org_y"], 1)
    out = with_incident(s, "org_x", "camera", 4, [("neo", "n1.png"), ("neo", "n2.png")])
    x = [i for i in out if i.org == "org_x"]
    assert [i.incident for i in x] == [None] * 4 + ["camera"] * 5 and {i.source for i in x[4:]} == {"neo"}
    assert len({i.key for i in x}) == 9 and x[4].key.startswith("landing/source=x/replay-camera/")
    assert [i.at for i in out] == [i.at for i in s] and [i for i in out if i.org == "org_y"] == [i for i in s if i.org == "org_y"]


@pytest.mark.parametrize("kind, after, pool", [("camera", 0, []), ("dark", 3, []), ("dark", -1, []), ("fire", 0, [])])
def test_bad_incident(kind, after, pool):
    with pytest.raises(ValueError):
        with_incident(schedule(CASES, IMAGES, ["org_x"], 1), "org_x", kind, after, pool)


def picture(fmt):
    x = (np.random.default_rng(0).random((48, 64, 3)) * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(x).save(buf, fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_marked_copies_differ_only_in_a_comment(fmt):
    raw = picture(fmt)
    a, b = mark(raw, 1), mark(raw, 2)
    assert len({raw, a, b}) == 3
    kind = imaging.inspect(a)[0]
    assert imaging.strip_metadata(a, kind) == imaging.strip_metadata(raw, kind)


def test_damage():
    raw = picture("PNG")
    read = lambda b: cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_GRAYSCALE)      # noqa: E731
    assert read(damage(raw, "dark")).mean() == pytest.approx(read(raw).mean() / 2, abs=1)
    assert cv2.Laplacian(read(damage(raw, "blur")), cv2.CV_64F).var() < cv2.Laplacian(read(raw), cv2.CV_64F).var() / 10


def test_folder_store_stays_inside(tmp_path):
    s = FolderS3(str(tmp_path / "s3"))
    s.put_object("b", "landing/a.jpg", b"x", Metadata={"case-id": "c"})
    got = s.get_object("b", "landing/a.jpg")
    assert (got["Body"].read(), got["Metadata"]) == (b"x", {"case-id": "c"})
    with pytest.raises(ValueError):
        s.put_object("b", "../ngoai.txt", b"x")


def test_queue_retries_then_gives_up():
    seen, guard = {}, threading.Lock()

    def f(event):
        bad = []
        with guard:
            for r in event["Records"]:
                seen.setdefault(r["body"], []).append(r["attributes"]["ApproximateReceiveCount"])
                if r["body"] == "1" or (r["body"] == "2" and len(seen["2"]) < 2):
                    bad.append({"itemIdentifier": r["messageId"]})
        return {"batchItemFailures": bad}
    q = LocalQueue(f, 3)
    q.send(list(range(20)))
    assert q.wait_idle(5)
    q.close()
    assert seen["1"] == ["1", "2", "3"] and seen["2"] == ["1", "2"] and len(seen) == 20
    assert [b for _, b, _ in q.dead] == ["1"]


def test_queue_survives_a_crashing_handler():
    q = LocalQueue(lambda e: 1 / 0, 1)
    q.send(["a"])
    assert q.wait_idle(5) and len(q.dead) == 1
    q.close()


@pytest.mark.parametrize("since, say", [("rop_vl=2015-13-01", "YYYY-MM-DD"), ("khac=2015-01-01", "YYYY-MM-DD"), ("ostrava=2015-01-01", "không nằm trong --orgs")])
def test_bad_since_is_refused(since, say, capsys):
    from services.ropctl.__main__ import main
    with pytest.raises(SystemExit):
        main(["replay", "--orgs", "rop_vl", "--since", since, "--dry-run"])
    assert say in capsys.readouterr().err
