"""Tra cứu ảnh: chỉ thấy ảnh của đơn vị mình, số đếm khớp với danh sách, nhóm trùng không để lộ ảnh ở nơi khác. Số liệu bịa."""
import itertools

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app import explore
from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, token

DB = "rop_explore_test"


class Links:
    def url(self, key, seconds):
        return f"https://s3.invalid/{key}"


def image(i, org="o1", rop=None, stage=None, patient="s:SECRET1", **more):
    return {"_id": i, "org_id": org, "source": "ostrava", "source_path": "001_F_GA41_BW2905.jpg", "device": "RetCam", "eye": None, "width": 640, "height": 480, "patient_key": patient,
            "case_id": "c", "labels": {"raw": {"DG": "11"}, "unified": {"rop_binary": rop, "rop_stage": stage, "aggressive_rop": None, "plus_status": None, "treated": None}},
            "qc": {"brightness": 60, "flags": []}, "status": "ingested", "exclude_reason": None, "split": "train", "dup_group": None, "also_seen_at": [], **more}


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    d.users.insert_many([{"_id": u, "org_id": o, "roles": [], "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                         for u, o, m in (("viewer", "o1", 0xA0), ("far", "o2", 0xA0), ("noimg", "o1", 0x80), ("nolabel", "o1", 0x20), ("sys", None, 0x3F0000))])
    d.images.insert_many([
        image("a1", rop=1, stage=2, dup_group="g1"), image("a2", rop=0, dup_group="g1", split="test", patient="s:SECRET2", eye="OD"),
        image("a3", rop=1, stage=1, dup_group="g2", qc={"flags": ["label_conflict_near_duplicate"]}), image("z3", "o2", rop=0, dup_group="g2"),
        image("a4", dup_group="g3", split=None, device=None), image("a5", rop=0, dup_group="g3", split="train", qc={"flags": ["cross_patient_duplicate"]}),
        image("a6", rop=0, qc={"flags": ["too_dark", "no_patient_id"]}, also_seen_at=[{"source": "ostrava", "source_path": "BW2905"}]),
        image("a7", qc={"flags": ["label_conflict_exact_duplicate"]}, split=None, also_seen_at=[{"source": "upload", "org_id": "o2", "source_path": "FARKEY"}, {"source": "shenzhen", "source_path": "FARKEY"}]),
        image("b1", "o2", dup_group="g4"), image("b2", "o2", dup_group="g4", eye="OS"),
        image("x1", status="excluded", exclude_reason="held_out_toxoplasma_DG13", split=None), image("d1", rop=1, status="deleted", dup_group="g1")])
    yield d
    cl.drop_database(DB)


def get(db, path, who="viewer", storage=Links()):
    return TestClient(create_app(MONGO_URI, DB, "", storage=storage)).get(path, headers=token(db, who))


def ids(r):
    return [x["image_id"] for x in r.json()["rows"]]


@pytest.mark.parametrize("path", ["images", "images/summary", "duplicates"])
def test_only_own_org_and_both_permissions(db, path):
    assert get(db, f"/orgs/o1/{path}").status_code == 200
    assert [get(db, f"/orgs/o1/{path}", who).status_code for who in ("far", "noimg", "nolabel", "sys")] == [404, 403, 403, 403]


def test_no_patient_data_in_answers(db):
    for path in ("images", "images?status=excluded", "duplicates"):
        text = get(db, f"/orgs/o1/{path}").text
        assert not any(x in text for x in ("SECRET", "BW2905", "source_path", "bronze", "z3", "d1", "g1", "FARKEY", "o2", "label_conflict"))


def test_filters(db):
    want = {"": ["a1", "a2", "a3", "a4", "a5", "a6", "a7"], "?status=excluded": ["x1"], "?label=rop": ["a1", "a3"], "?label=unknown": ["a4", "a7"], "?label=stage_2": ["a1"],
            "?split=none": ["a4", "a7"], "?split=test": ["a2"], "?flag=none": ["a1", "a2", "a3", "a4", "a7"], "?flag=too_dark": ["a6"], "?flag=label_conflict_near_duplicate": [], "?flag=label_conflict_exact_duplicate": [], "?flag=cross_patient_duplicate": ["a5"], "?flag=&device=&source=": ["a1", "a2", "a3", "a4", "a5", "a6", "a7"],
            "?device=none": ["a4"], "?dup=near": ["a1", "a2", "a4", "a5"], "?dup=exact": ["a6"], "?label=no_rop&split=train": ["a5", "a6"], "?label=stage_2&split=test": []}
    assert {q: ids(get(db, f"/orgs/o1/images{q}")) for q in want} == want
    assert all(get(db, f"/orgs/o1/images{q}").json()["total"] == len(v) for q, v in want.items())
    assert [get(db, f"/orgs/o1/images?{q}").status_code for q in ("label=x", "split=x", "status=deleted", "page=-1")] == [422] * 4
    assert ids(get(db, "/orgs/o1/images?device=$status")) == []                                          # chữ người dùng gõ không thành tên trường


def test_every_count_is_what_the_filter_returns(db):
    start = get(db, "/orgs/o1/images").json()["facets"]
    choices = [[(k, None)] + [(k, v) for v in values] for k, values in (("label", ("rop", "no_rop", "unknown", "stage_2")), *((k, start[k]) for k in ("split", "flag", "dup", "device", "status")))]
    own = explore.own_of(db, "o1")
    for picked in itertools.product(*choices):
        f = {"source": None, **dict(picked)}
        f["status"] = f["status"] or "ingested"
        for k, values in explore.facets(db, f, own).items():
            for v, n in values.items():
                assert db.images.count_documents(explore.query_of(f | {k: v}, own)) == n, (f, k, v)


def test_card_and_summary(db):
    r = get(db, "/orgs/o1/images").json()
    assert r["summary"] == {"used": 7, "excluded": 1, "unknown": 2, "groups": 2}
    one = {x["image_id"]: x for x in r["rows"]}
    assert one["a1"]["near"] == 1 and one["a1"]["thumb"] == "https://s3.invalid/objects/thumbs/a1.webp" and one["a1"]["label"]["rop_stage"] == 2
    assert one["a3"]["near"] == 0 and one["a3"]["qc_flags"] == []                       # ảnh giống nó nằm ở đơn vị khác: không nói ra
    assert one["a5"]["qc_flags"] == ["cross_patient_duplicate"] and one["a7"]["exact"] == 0
    assert one["a6"]["exact"] == 1 and one["a4"]["split"] is None and one["a7"]["qc_flags"] == []
    assert [get(db, f"/images/{i}").json()["qc_flags"] for i in ("a3", "a5", "a7")] == [[], ["cross_patient_duplicate"], []]
    assert get(db, "/orgs/o1/images/summary").json() == r["summary"]
    assert get(db, "/orgs/o1/images", storage=None).json()["rows"][0]["thumb"] is None


def test_pages_do_not_repeat_or_skip(db, monkeypatch):
    monkeypatch.setattr(explore, "PAGE", 3)
    pages = [ids(get(db, f"/orgs/o1/images?page={p}")) for p in range(4)]
    assert [len(p) for p in pages] == [3, 3, 1, 0] and sorted(sum(pages, [])) == ["a1", "a2", "a3", "a4", "a5", "a6", "a7"]


def test_duplicate_groups(db):
    r = get(db, "/orgs/o1/duplicates").json()
    assert r["total"] == 2 and r["differ"] == {"label": 1, "split": 1, "eye": 0, "patient": 1} and r["compared"] == {"label": 1, "split": 2, "eye": 0, "patient": 2}
    first, second = r["groups"]
    assert [x["image_id"] for x in first["images"]] == ["a1", "a2"] and first["differ"] == ["label", "split", "patient"] and first["unknown"] == ["eye"]          # một ảnh không ghi mắt: không phải khác mắt
    assert [x["image_id"] for x in second["images"]] == ["a4", "a5"] and second["differ"] == [] and second["unknown"] == ["label", "eye"]          # một ảnh chưa rõ nhãn: không phải khác nhãn
    assert get(db, "/orgs/o2/duplicates", "far").json()["total"] == 1
    assert get(db, "/orgs/o1/duplicates?page=1").json()["groups"] == []


def test_an_empty_org(db):
    db.images.delete_many({"org_id": "o2"})
    r = get(db, "/orgs/o2/images", "far").json()
    assert r["summary"] == {"used": 0, "excluded": 0, "unknown": 0, "groups": 0} and r["total"] == 0 and r["rows"] == []
