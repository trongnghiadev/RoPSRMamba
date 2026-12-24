"""Thống kê chung: mỗi bệnh nhân góp một lần, ẩn ô nhỏ theo số có nhiễu, ngân sách, công bố dùng chung và quyền. Database riêng, số liệu bịa."""
import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from experiments import e17_private_stats as e17
from services.api.app import shared_stats as ss
from services.api.app.main import create_app
from services.api.app.registry import Refused
from services.api.tests.conftest import MONGO_URI, REDIS_URL, needs_redis, token

DB = "rop_shared_stats_test"
SEED = Path(__file__).resolve().parents[3] / "seed"
NOW = datetime(2026, 4, 7, 9, tzinfo=timezone.utc)
AGG = 1 << 23


def exact(counts):                       # thay cơ chế nhiễu khi cần so đúng số
    return list(counts)


def add(db, org, n, rop, ga=27.0, bw=900.0, stage=None, device="Phoenix ICON", tag="a", when=datetime(2022, 3, 1), status="ingested"):
    ids = [f"{org}:{tag}{i}" for i in range(n)]
    db.cases.insert_many([{"_id": f"c-{p}", "org_id": org, "patient_key": p, "ga_weeks": ga, "birth_weight_g": bw, "exam_date": when} for p in ids])
    db.images.insert_many([{"_id": f"i-{p}", "org_id": org, "patient_key": p, "case_id": f"c-{p}", "status": status, "device": device,
                            "labels": {"unified": {"rop_binary": rop, "rop_stage": stage}}} for p in ids])


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    v = json.loads((SEED / "validators.json").read_text(encoding="utf-8"))
    d.create_collection("privacy_ledger", validator={"$jsonSchema": v["privacy_ledger"], "$expr": v["_expr"]["privacy_ledger"]})
    d.create_collection("audit_logs", validator={"$jsonSchema": v["audit_logs"]})
    d.privacy_ledger.create_index([("user_id", 1), ("month", 1)], unique=True)
    d.organizations.insert_many([{"_id": o, "status": "active", "share_aggregate": s} for o, s in (("o1", True), ("o2", True), ("o3", True), ("no", False))])
    d.users.insert_many([{"_id": u, "org_id": "o1", "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                         for u, m in (("agg", AGG), ("agg2", AGG), ("doctor", 0x1FF7), ("admin", 0x3F0000))])
    add(d, "o1", 40, 1, stage=2)
    add(d, "o2", 60, 0)
    add(d, "o3", 3, 1, ga=38.0, bw=3000.0, stage=1)
    add(d, "no", 50, 1, ga=30.0, bw=1200.0)
    yield d
    cl.drop_database(DB)


def user(uid="agg"):
    return SimpleNamespace(id=uid, org_id="o1")


def api(db, url=""):
    return TestClient(create_app(MONGO_URI, DB, url))


def test_each_patient_counts_once(db):
    p = "o1:a0"                          # thêm lượt khám và ảnh cho cùng một người: chỉ đổi ô, không tăng tổng
    before = {t: ss.count(t, ss.patients(db, ["o1", "o2", "o3"]), 2022 if v["year"] else None) for t, v in ss.TEMPLATES.items()}
    db.cases.insert_many([{"_id": f"x{i}", "org_id": "o1", "patient_key": p, "ga_weeks": 27.0, "birth_weight_g": 900.0,
                           "exam_date": datetime(2022, 1 + i, 1)} for i in range(6)])
    db.images.insert_many([{"_id": f"xi{i}", "org_id": "o1", "patient_key": p, "status": "ingested", "device": "RetCam",
                            "labels": {"unified": {"rop_binary": 1, "rop_stage": 3}}} for i in range(6)])
    for t, v in ss.TEMPLATES.items():
        after = ss.count(t, ss.patients(db, ["o1", "o2", "o3"]), 2022 if v["year"] else None)
        assert sum(after) == sum(before[t]) and sum(abs(a - b) for a, b in zip(after, before[t])) <= 2


def test_removing_a_patient_changes_one_count_by_one(db):
    rows = ss.patients(db, ["o1", "o2", "o3"])
    for t, v in ss.TEMPLATES.items():
        y = 2022 if v["year"] else None
        full = ss.count(t, rows, y)
        for i in (0, 50, 102):
            assert sum(abs(a - b) for a, b in zip(full, ss.count(t, rows[:i] + rows[i + 1:], y))) <= 1


def test_unknown_label_excluded_and_unkeyed_patient_ignored(db):
    add(db, "o1", 7, None, tag="unk")
    add(db, "o1", 7, 1, tag="bad", status="excluded")
    db.cases.insert_many([{"_id": f"nokey{i}", "org_id": "o1", "patient_key": None, "exam_date": datetime(2022, 3, 1)} for i in range(9)])
    rows = ss.patients(db, ["o1", "o2", "o3"])
    assert sum(ss.count("rop_rate_by_ga_bw", rows)) == 103 and sum(ss.count("stage_by_device", rows)) == 103
    assert sum(ss.count("cases_by_month", rows, 2022)) == 117 and sum(ss.count("cases_by_month", rows, 2021)) == 0


@pytest.mark.parametrize("ga,bw,cell", [(27.9, 999, ("<28", "<1000")), (28, 1000, ("28–31", "1000–1499")), (32, 1500, ("32–36", "1500–2499")),
                                        (37, 2500, ("≥37", "≥2500")), (None, float("nan"), (ss.UNKNOWN, ss.UNKNOWN))])
def test_groups(ga, bw, cell):
    assert (ss.group(ss.GA, ga), ss.group(ss.BW, bw)) == cell and cell in ss.domain("rop_rate_by_ga_bw")


def test_stage_and_unknown_device():
    p = {"rop": 1, "worst": (0.5, "máy lạ")}
    assert ss.cell_of("stage_by_device", p) == ((ss.UNKNOWN, ss.STAGES[-1]), "patients")
    assert ss.cell_of("stage_by_device", {"rop": 0, "worst": (0, "RetCam")}) == (("RetCam", ss.STAGES[0]), "patients")
    assert ss.cell_of("stage_by_device", {"rop": 1, "worst": (3.5, "RetCam")}) == (("RetCam", "3"), "patients")


def test_mechanism_meets_epsilon_and_noise_model_matches():
    for t in ss.TEMPLATES.values():
        m, scale = ss.laplace(t["epsilon"])
        assert m.map(1) <= t["epsilon"] and scale == pytest.approx(1 / t["epsilon"])
        z = m([0] * 20000)
        values, p = ss.noise_pmf(scale)
        sd = float((values ** 2 * p).sum()) ** 0.5
        assert p.sum() == pytest.approx(1) and abs(statistics.fmean(z)) < 5 * sd / 141 and statistics.pstdev(z) == pytest.approx(sd, rel=0.08)
        e = e17.noise(t["epsilon"], 200000)                                    # E17 dùng numpy: phải cùng phân bố
        assert abs(e.mean()) < 5 * sd / 447 and e.std() == pytest.approx(sd, rel=0.03)


def test_margins_cover_95_percent():
    """Ô thật 60 người, 24 có ROP: khoảng sai số trả ra phải chứa số thật ở khoảng 95 % số lần."""
    t, runs = ss.TEMPLATES["rop_rate_by_ga_bw"], 40000
    x = [24, 36] + e17.noise(t["epsilon"], (runs, 2))
    m = ss.release("rop_rate_by_ga_bw", [0] * 50, noise=(lambda c: [24, 36] + [0] * 48, 1 / t["epsilon"]))
    total = x.sum(1)
    assert 0.95 <= (abs(total - 60) <= m["count_margin_95"]).mean() < 0.98
    assert m["cells"][0]["rate_margin_95"] == pytest.approx(ss.margin(1 / t["epsilon"], level=0.95 ** 0.5) / 60, abs=0.001)
    assert (abs(x[:, 0] / total - 0.4) <= ss.margin(1 / t["epsilon"], level=0.95 ** 0.5) / total).mean() >= 0.95


def test_release_uses_the_threshold_of_its_own_table():
    for name, t in ss.TEMPLATES.items():
        n = len(ss.domain(name)) * len(t["parts"])
        assert ss.release(name, [0] * n)["shown_from"] == ss.threshold(1 / t["epsilon"], len(t["parts"]))


@pytest.mark.parametrize("epsilon,parts", [(0.5, 2), (0.3, 1), (0.2, 1), (1.0, 1)])
def test_threshold_bounds_the_leak(epsilon, parts):
    z, p = ss.noise_pmf(1 / epsilon, parts)
    low = ss.threshold(1 / epsilon, parts)
    assert p[z + ss.K_MIN - 1 >= low].sum() <= ss.LEAK < p[z + ss.K_MIN - 1 >= low - 1].sum()


def test_table_depends_only_on_noisy_counts():
    n = len(ss.domain("rop_rate_by_ga_bw")) * 2
    noisy = [30, 10] + [-9, 40] + [2, 1] + [0] * (n - 6)
    t = ss.release("rop_rate_by_ga_bw", [0] * n, noise=(lambda c: noisy, 2.0))
    a, b, c = t["cells"][:3]
    assert (a["patients"], a["rop"], a["rop_rate"]) == (40, 30, 0.75) and (b["patients"], b["rop"], b["rop_rate"]) == (40, 0, 0.0)
    assert c == {"ga_weeks": "<28", "birth_weight_g": "1500–2499", "hidden": True} and len(t["cells"]) == 25


def test_api_result(db, monkeypatch):
    monkeypatch.setattr(ss, "laplace", lambda e: (exact, 1 / e))
    r = api(db).post("/stats/shared/rop_rate_by_ga_bw", headers=token(db, "agg"))
    b = r.json()
    assert r.status_code == 200 and b["charged"] is True and b["epsilon_remaining"] == 1.5 and b["orgs_included"] == ["o1", "o2", "o3"]
    shown = [c for c in b["cells"] if not c["hidden"]]
    assert shown == [{"ga_weeks": "<28", "birth_weight_g": "<1000", "hidden": False, "patients": 100, "rop": 40, "rop_rate": 0.4, "rate_margin_95": 0.07}]     # 3 người của o3 bị ẩn, "no" không tính
    assert "o1:a" not in r.text


def test_repeat_and_other_user_get_the_same_noise(db):
    c = api(db)
    first = c.post("/stats/shared/stage_by_device", headers=token(db, "agg")).json()
    again = c.post("/stats/shared/stage_by_device", headers=token(db, "agg")).json()
    other = c.post("/stats/shared/stage_by_device", headers=token(db, "agg2")).json()
    assert first["cells"] == again["cells"] == other["cells"] and db.privacy_releases.count_documents({}) == 1
    assert (first["charged"], again["charged"], other["charged"]) == (True, False, True)
    assert again["epsilon_remaining"] == other["epsilon_remaining"] == 1.7
    assert db.audit_logs.count_documents({"action": "stats.cross_org"}) == 2


def test_release_key_covers_every_setting(db, monkeypatch):
    ids = [ss.request(db, user(), "stage_by_device", now=NOW)[0]["_id"]]
    for change in (lambda: monkeypatch.setattr(ss, "VERSION", "ss-x"), lambda: monkeypatch.setattr(ss, "K_MIN", 7),
                   lambda: monkeypatch.setitem(ss.TEMPLATES["stage_by_device"], "epsilon", 0.4)):
        change()
        ids.append(ss.request(db, user(), "stage_by_device", now=NOW)[0]["_id"])
    assert len(set(ids)) == 4


def test_inactive_org_is_left_out(db):
    db.organizations.insert_one({"_id": "off", "status": "locked", "share_aggregate": True})
    assert ss.request(db, user(), "stage_by_device", now=NOW)[0]["orgs_included"] == ["o1", "o2", "o3"]


def test_new_month_or_changed_consent_is_a_new_paid_release(db):
    a, _ = ss.request(db, user(), "stage_by_device", now=NOW)
    b, charged = ss.request(db, user(), "stage_by_device", now=NOW.replace(month=5))
    assert a["_id"] != b["_id"] and charged and ss.remaining(db, "agg", NOW) == 1.7
    db.organizations.insert_one({"_id": "o4", "status": "active", "share_aggregate": True})
    c, charged = ss.request(db, user(), "stage_by_device", now=NOW)
    assert c["_id"] != a["_id"] and charged and ss.remaining(db, "agg", NOW) == 1.4


def test_budget_is_spent_exactly_then_refused(db, monkeypatch):
    monkeypatch.setitem(ss.TEMPLATES["cases_by_month"], "epsilon", 0.2)          # 0,5 + 0,3 + 6 × 0,2: cộng số thực dễ lệch 2,0
    ss.request(db, user(), "rop_rate_by_ga_bw", now=NOW)
    ss.request(db, user(), "stage_by_device", now=NOW)
    for y in range(2015, 2021):
        ss.request(db, user(), "cases_by_month", y, NOW)
    assert ss.remaining(db, "agg", NOW) == 0
    n = db.privacy_releases.count_documents({})
    with pytest.raises(Refused) as e:
        ss.request(db, user(), "cases_by_month", 2021, NOW)
    assert (e.value.code, e.value.reason) == (429, "privacy_budget_exhausted") and db.privacy_releases.count_documents({}) == n
    assert ss.request(db, user(), "cases_by_month", 2015, NOW)[1] is False      # bảng đã trả vẫn đọc lại được
    d = db.privacy_ledger.find_one({"user_id": "agg"})
    assert d["epsilon_used"] == 2.0 and sum(q["epsilon"] for q in d["queries"]) == pytest.approx(2.0)


def test_parallel_requests_never_overspend(db):
    """Không có khóa Redis: chỉ cập nhật có điều kiện của MongoDB giữ ngân sách."""
    def one(y):
        try:
            return ss.request(db, user(), "cases_by_month", 2000 + y % 25, NOW)
        except Refused as e:
            return e.reason
    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(one, range(50)))
    d = db.privacy_ledger.find_one({"user_id": "agg"})
    assert d["epsilon_used"] == 2.0 and len(d["queries"]) == 4 == db.privacy_releases.count_documents({})
    assert sum(g != "privacy_budget_exhausted" and g[1] for g in got) == 4


def test_parallel_users_see_one_release(db):
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda i: ss.request(db, user(f"u{i}"), "stage_by_device", now=NOW)[0]["cells"], range(16)))
    assert all(g == got[0] for g in got) and db.privacy_releases.count_documents({}) == 1


def test_failure_after_charge_is_not_charged_again(db, monkeypatch):
    monkeypatch.setattr(ss, "patients", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        ss.request(db, user(), "stage_by_device", now=NOW)
    monkeypatch.undo()
    assert ss.request(db, user(), "stage_by_device", now=NOW)[1] is False and ss.remaining(db, "agg", NOW) == 1.7
    assert db.audit_logs.count_documents({"actor_id": "agg", "action": "stats.cross_org"}) == 1


@pytest.mark.parametrize("path,code", [("nope", 404), ("cases_by_month", 422), ("cases_by_month?year=1999", 422), ("stage_by_device?year=2022", 422)])
def test_bad_requests_cost_nothing(db, path, code):
    assert api(db).post(f"/stats/shared/{path}", headers=token(db, "agg")).status_code == code
    assert db.privacy_ledger.count_documents({}) == 0


def test_needs_three_orgs(db):
    db.organizations.update_one({"_id": "o3"}, {"$set": {"share_aggregate": False}})
    r = api(db).post("/stats/shared/stage_by_device", headers=token(db, "agg"))
    assert (r.status_code, r.json()["detail"]) == (409, "not_enough_orgs") and db.privacy_ledger.count_documents({}) == 0


@pytest.mark.parametrize("who", ["doctor", "admin"])
def test_permission(db, who):
    c = api(db)
    assert c.get("/stats/shared", headers=token(db, who)).status_code == 403
    assert c.post("/stats/shared/stage_by_device", headers=token(db, who)).status_code == 403


def test_list_shows_price_and_budget(db):
    b = api(db).get("/stats/shared", headers=token(db, "agg")).json()
    assert b["epsilon_remaining"] == 2.0 and {t["id"]: t["epsilon"] for t in b["templates"]} == {"rop_rate_by_ga_bw": 0.5, "stage_by_device": 0.3, "cases_by_month": 0.5}
    assert db.privacy_ledger.count_documents({}) == 0


@needs_redis
def test_one_query_at_a_time(db, rds):
    c = api(db, REDIS_URL)
    rds.set("lock:eps:agg", "someone", px=5000)
    r = c.post("/stats/shared/stage_by_device", headers=token(db, "agg"))
    assert (r.status_code, r.json()["detail"]) == (409, "query_in_progress") and db.privacy_ledger.count_documents({}) == 0
    rds.delete("lock:eps:agg")
    assert c.post("/stats/shared/stage_by_device", headers=token(db, "agg")).status_code == 200
