"""GET /cases/{id}/timeline: thứ tự, gộp nhãn, mốc, cảnh báo và quyền. Database riêng, không cần dump."""
from datetime import datetime, timedelta, timezone

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app.main import create_app
from services.api.app.timeline import axis_of, events, order, visit_label, warnings
from services.api.tests.conftest import MONGO_URI, token

DB = "rop_timeline_test"
NOTHING = {"rop": None, "max_stage": None, "aggressive_rop": None, "plus_status": None, "treated": None}
DAY0 = datetime(2026, 1, 5, tzinfo=timezone.utc)


def case(i, week, org="o1", patient="s:p1", sim=("exam_date",), **kw):
    return {"_id": i, "org_id": org, "case_code": f"CODE-{i}", "patient_key": patient, "ga_weeks": 26, "birth_weight_g": 800, "sex": "F",
            "pma_weeks": week, "exam_date": DAY0 + timedelta(weeks=week or 0), "device": "RetCam", "simulated_fields": list(sim), **kw}


def image(i, case_id, rop, stage=None, treated=False, org="o1", status="ingested", eye="OD", **unified):
    return {"_id": i, "case_id": case_id, "org_id": org, "status": status, "eye": eye, "patient_key": "s:p1", "source_path": "p1.jpg",
            "labels": {"unified": {"rop_binary": rop, "rop_stage": stage, "treated": treated, **unified}}}


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    d.users.insert_many([{"_id": u, "org_id": o, "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                         for u, o, m in (("doctor", "o1", 0x1FF7), ("no_case", "o1", 0x1FF7 & ~1), ("no_result", "o1", 0x1FF7 & ~0x80), ("no_compare", "o1", 0x1FF7 & ~0x1000), ("other", "o2", 0x1FF7))])
    d.cases.insert_many([case("v4", 40), case("v1", 32), case("v3", 38), case("v2", 34),
                         case("p2", 33, patient="s:p2"), case("far", 36, org="o2"), case("alone", 35, patient=None)])
    d.images.insert_many([image("i1", "v1", 0), image("i2a", "v2", 1, 2), image("i2b", "v2", 0), image("i2x", "v2", 1, 3, status="excluded"),
                          image("i3", "v3", None, None, True), image("i4", "v4", 0), image("ifar", "far", 1, 3, org="o2")])
    d.models.insert_one({"_id": "m:1", "status": "active"})
    d.predictions.insert_many([{"_id": f"p{i}", "image_id": i, "model_version": "m:1", "pred": p, "confidence": 0.9, "low_confidence": False,
                                "simulated": False} for i, p in (("i1", "no_rop"), ("i2a", "rop"), ("i2b", "no_rop"), ("i4", "no_rop"))])
    d.predictions.insert_one({"_id": "old", "image_id": "i3", "model_version": "m:0", "pred": "rop", "simulated": False})      # mô hình khác
    yield d
    cl.drop_database(DB)


def get(db, who="doctor", case_id="v3"):
    return TestClient(create_app(MONGO_URI, DB, "")).get(f"/cases/{case_id}/timeline", headers=token(db, who))


def test_visits_events_and_predictions(db):
    r = get(db)
    b = r.json()
    assert r.status_code == 200 and b["axis"] == "pma" and b["patient_known"] is True and b["model_version"] == "m:1"
    assert [v["case_id"] for v in b["visits"]] == ["v1", "v2", "v3", "v4"]
    assert [(v["label"]["rop"], v["label"]["max_stage"], v["label"]["treated"]) for v in b["visits"]] == [
        (False, None, False), (True, 2, False), (None, None, True), (False, None, False)]       # ảnh excluded (giai đoạn 3) không tính
    assert b["events"] == [{"type": "first_rop", "case_id": "v2"}, {"type": "first_treated", "case_id": "v3"},
                           {"type": "first_no_rop_after_rop", "case_id": "v4"}]
    assert b["visits"][1]["prediction"] == {"rop": True, "images": 2, "images_rop": 1, "simulated": False} and b["visits"][2]["prediction"] is None
    assert b["warnings"] == [] and b["visits"][0]["exam_date_simulated"] is True and b["visits"][0]["pma_simulated"] is False
    assert all(s not in r.text for s in ("s:p1", ".jpg", "birth_weight", "ifar", "i2x"))


def test_prediction_drop_without_treatment(db):
    db.images.update_one({"_id": "i3"}, {"$set": {"labels.unified": {"rop_binary": 0, "rop_stage": None, "treated": False}}})
    db.predictions.insert_one({"_id": "p3", "image_id": "i3", "model_version": "m:1", "pred": "no_rop", "simulated": True})
    b = get(db).json()
    assert b["warnings"] == [{"type": "prediction_rop_disappears", "from_case_id": "v2", "to_case_id": "v3", "simulated": True}]
    assert b["visits"][2]["prediction"]["simulated"] is True


def test_no_active_model_still_shows_labels(db):
    db.models.delete_many({})
    b = get(db).json()
    assert b["model_version"] is None and len(b["visits"]) == 4 and all(v["prediction"] is None for v in b["visits"])


def test_unknown_patient_shows_only_that_visit(db):
    db.cases.insert_one(case("alone2", 36, patient=None))
    b = get(db, case_id="alone").json()
    assert b["patient_known"] is False and [v["case_id"] for v in b["visits"]] == ["alone"]
    assert b["visits"][0]["label"] == NOTHING


def test_access(db):
    assert get(db, "no_case").status_code == 403 and get(db, "no_result").status_code == 403 and get(db, "no_compare").status_code == 403
    assert get(db, "other").status_code == 404 and get(db, case_id="khong_co").status_code == 404
    assert [v["case_id"] for v in get(db, "other", "far").json()["visits"]] == ["far"]          # cùng mã bệnh nhân, khác đơn vị


def test_simulated_pma_is_not_used_for_ordering(db):
    """PMA giả lập ngược thứ tự khám: sắp theo ngày khám thật."""
    db.cases.insert_many([case("a", 40, patient="s:q", sim=("pma_weeks",)) | {"exam_date": DAY0},
                          case("b", 33, patient="s:q", sim=("pma_weeks",)) | {"exam_date": DAY0 + timedelta(days=7)}])
    b = get(db, case_id="b").json()
    assert b["axis"] == "exam_date" and [v["case_id"] for v in b["visits"]] == ["a", "b"]


def test_axis_needs_real_values_everywhere():
    assert axis_of([case("a", 33), case("b", None)]) is None
    assert axis_of([case("a", 33, sim=("pma_weeks", "exam_date"))]) is None


def test_label_and_events_without_data():
    assert visit_label([]) == NOTHING


def visits(*rows):
    """Mỗi lượt là danh sách (mắt, nhãn ROP, đã điều trị, dự đoán)."""
    out = []
    for n, imgs in enumerate(rows):
        units = [{"eye": e, "rop_binary": r, "treated": t, "pred": p} for e, r, t, p in imgs]
        out.append({"case_id": "abcdef"[n], "images": units, "label": visit_label(units), "prediction": {"simulated": False}})
    return out


def kinds(v):
    return [(e["type"], e["case_id"]) for e in events(v)]


def pairs(v):
    return [(w["from_case_id"], w["to_case_id"]) for w in warnings(v)]


def test_unknown_is_not_false():
    assert visit_label([{"rop_binary": None, "treated": None, "plus_status": "pre-plus"}, {"plus_status": "plus"}]) == NOTHING | {"plus_status": "plus"}
    lab = visit_label([{"rop_binary": 1, "rop_stage": 1, "aggressive_rop": False}, {"rop_binary": 1, "rop_stage": None, "aggressive_rop": True}])
    assert (lab["rop"], lab["max_stage"], lab["aggressive_rop"]) == (True, 1, True)


def test_no_rop_event_needs_every_affected_eye():
    both = [("OD", 1, False, None), ("OS", 1, False, None)]
    od, os_ = [("OD", 0, False, None)], [("OS", 0, False, None)]
    assert kinds(visits([("OS", 1, False, None)], od)) == [("first_rop", "a")]                 # chụp mắt khác
    assert kinds(visits(both, os_)) == [("first_rop", "a")]
    assert kinds(visits(both, os_, od)) == [("first_rop", "a"), ("first_no_rop_after_rop", "c")]
    laser = [("OD", None, True, None), ("OS", 0, False, None)]                                 # OD đã laser nên không có nhãn ROP
    assert kinds(visits(both, laser)) == [("first_rop", "a"), ("first_treated", "b")]
    assert kinds(visits([(None, 1, False, None)], [(None, 0, False, None)]))[-1] == ("first_no_rop_after_rop", "b")
    assert kinds(visits([("OD", 0, False, None)], od)) == []


def test_warning_compares_the_same_eye():
    rop, no = [("OD", None, False, "rop")], [("OD", None, False, "no_rop")]
    assert pairs(visits(rop, no)) == [("a", "b")]
    assert pairs(visits(rop, [("OS", None, False, "no_rop")])) == []
    assert pairs(visits(rop, no + [("OD", None, False, None)])) == []                          # lượt sau mới có dự đoán cho một phần ảnh
    assert pairs(visits([("OD", None, True, None)], rop, no)) == []                            # đã điều trị ở lượt sớm hơn
    assert pairs(visits(rop, no, rop, no)) == [("a", "b"), ("c", "d")]


def test_same_week_falls_back_to_date_then_code():
    c = [case("b", 33), case("a", 33), case("z", 33) | {"exam_date": DAY0}]
    assert [x["_id"] for x in order(c, "pma")] == ["z", "a", "b"]
