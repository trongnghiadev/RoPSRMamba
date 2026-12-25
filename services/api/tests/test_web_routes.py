"""Các route phục vụ trang web: đăng nhập giả lập, /me, danh sách bệnh nhân, khu quản trị. Database riêng, số liệu bịa."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app.access import BIT, REG, ROOT, mask_of
from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, REDIS_URL, needs_redis, token
from services.ropctl.queues import LocalQueue

DB = "rop_web_test"


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    d.users.insert_many([{"_id": u, "org_id": o, "roles": ["doctor"], "email": f"{u}@demo.invalid", "effective_mask": Int64(m), "perm_version": 3, "status": s}
                         for u, o, m, s in (("doc", "o1", 0x81, "active"), ("none", "o1", 0x80, "active"), ("off", "o1", 0x81, "disabled"))])
    d.cases.insert_many([{"_id": f"{p}-{i}", "org_id": o, "patient_key": k, "ga_weeks": 27.0}
                         for p, o, k, n in (("a", "o1", "s:SECRET1", 3), ("b", "o1", "s:SECRET2", 2), ("c", "o1", "s:SECRET3", 1), ("d", "o1", None, 9), ("e", "o2", "s:FAR", 5))
                         for i in range(n)])
    yield d
    cl.drop_database(DB)


def app(dev=True):
    return TestClient(create_app(MONGO_URI, DB, "", dev_login=dev), base_url="http://localhost")


def test_login_then_me(db):
    c = app()
    assert [u["id"] for u in c.get("/dev/users").json()] == ["doc", "none"] and "@" not in c.get("/dev/users").text
    t = c.post("/dev/login", json={"user_id": "doc"}).json()["token"]
    assert c.get("/me", headers={"Authorization": f"Bearer {t}"}).json() == {"id": "doc", "name": "doc", "org_id": "o1", "permissions": ["CASE_READ", "RESULT_VIEW"]}
    db.users.update_one({"_id": "doc"}, {"$set": {"display_name": "Nguyễn Văn An"}})
    assert c.get("/me", headers={"Authorization": f"Bearer {t}"}).json()["name"] == "Nguyễn Văn An"
    assert [u["name"] for u in c.get("/dev/users").json()] == ["Nguyễn Văn An", "none"]          # hồ sơ không ghi tên thì dùng mã
    assert c.post("/dev/login", json={"user_id": "off"}).status_code == 404


class Links:
    def url(self, key, seconds):
        return f"https://s3.invalid/{key}?t={seconds}"


def test_image_needs_view_permission_and_same_org(db):
    db.users.insert_many([{"_id": u, "org_id": o, "roles": [], "effective_mask": Int64(m), "perm_version": 1, "status": "active"}
                          for u, o, m in (("viewer", "o1", 0xA0), ("other", "o2", 0xA0))])
    common = {"org_id": "o1", "patient_key": "s:SECRET1", "source": "ostrava", "source_path": "001_F_GA41_BW2905.jpg", "device": "RetCam", "width": 640, "height": 480,
              "case_id": "a-0", "labels": {"raw": {"DG": "11"}, "unified": {"rop_binary": None, "treated": True}}}
    db.images.insert_many([{"_id": "i1", "status": "ingested", **common}, {"_id": "i2", "status": "excluded", **common}])
    c = TestClient(create_app(MONGO_URI, DB, "", storage=Links()))
    get = lambda i, who: c.get(f"/images/{i}", headers=token(db, who))       # noqa: E731
    r = get("i1", "viewer")
    assert r.json() == {"image_id": "i1", "source": "ostrava", "device": "RetCam", "eye": None, "width": 640, "height": 480, "case_id": "a-0", "qc_flags": [],
                        "label": {"rop_binary": None, "rop_stage": None, "aggressive_rop": None, "plus_status": None, "treated": True},
                        "preview": "https://s3.invalid/objects/silver/pv=pv-0.1/i1.png?t=300", "expires_in": 300}
    assert "SECRET" not in r.text and "BW2905" not in r.text and "bronze" not in r.text
    assert [get("i1", "other").status_code, get("i2", "viewer").status_code, get("nope", "viewer").status_code] == [404, 404, 404]
    assert get("i1", "none").status_code == 403 and c.get("/images/i1").status_code == 401
    assert TestClient(create_app(MONGO_URI, DB, "")).get("/images/i1", headers=token(db, "viewer")).json()["preview"] is None


def test_similar_images_get_thumbnail_links(db, monkeypatch):
    db.users.insert_one({"_id": "viewer", "org_id": "o1", "roles": [], "effective_mask": Int64(0xA0), "perm_version": 1, "status": "active"})
    db.images.insert_one({"_id": "i1", "org_id": "o1", "status": "ingested"})
    db.image_vectors.insert_one({"_id": "i1", "backbone_version": "b", "simulated": False})
    monkeypatch.setattr("services.api.app.similar.search", lambda *a, **k: [{"image_id": "i2"}])
    r = TestClient(create_app(MONGO_URI, DB, "", storage=Links())).get("/images/i1/similar", headers=token(db, "viewer")).json()
    assert r["results"] == [{"image_id": "i2", "thumb": "https://s3.invalid/objects/thumbs/i2.webp?t=300"}]


def test_dev_login_is_off_unless_asked(db, monkeypatch):
    monkeypatch.delenv("DEV_LOGIN", raising=False)
    c = app(None)
    assert c.get("/dev/users").status_code == 404 and c.post("/dev/login", json={"user_id": "doc"}).status_code == 404
    assert c.get("/me").status_code == 401


def test_dev_login_only_answers_localhost(db):
    c = app()
    assert c.get("/dev/users", headers={"Host": "evil.example"}).status_code == 404
    assert c.post("/dev/login", json={"user_id": "doc"}, headers={"Host": "evil.example"}).status_code == 404


def test_dev_login_refuses_aws(monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "api")
    with pytest.raises(RuntimeError):
        app()


def test_permissions_are_read_once_without_redis(db):
    c, head = app(), token(db, "doc")
    assert c.get("/me", headers=head).status_code == 200
    queries = lambda: db.client.admin.command("serverStatus")["opcounters"]["query"]       # noqa: E731
    before = queries()
    c.get("/me", headers=head)
    assert queries() - before == 3                                            # quyền: người dùng và đơn vị, mỗi thứ một lần; thêm một lần đọc tên người


@needs_redis
def test_permissions_changed_while_filling_the_cache(db, rds):
    api = create_app(MONGO_URI, DB, REDIS_URL)
    cache, head, real = api.state.cache, token(db, "doc"), api.state.cache.set_json

    def set_json(key, value, ttl):                                             # quyền đổi sau khi đọc, trước khi ghi cache
        if key == "perm:doc":
            db.users.update_one({"_id": "doc"}, {"$set": {"status": "disabled"}})
        real(key, value, ttl)
    cache.set_json = set_json
    assert TestClient(api).get("/me", headers=head).json()["detail"] == "user_disabled" and not rds.exists("perm:doc")


def test_patients(db):
    c = app()
    r = c.get("/orgs/o1/patients", headers=token(db, "doc"))
    assert r.json() == [{"case_id": "a-0", "visits": 3, "ga_weeks": 27.0}, {"case_id": "b-0", "visits": 2, "ga_weeks": 27.0}] and "SECRET" not in r.text
    assert len(c.get("/orgs/o1/patients?min_visits=1", headers=token(db, "doc")).json()) == 3
    assert c.get("/orgs/o2/patients", headers=token(db, "doc")).status_code == 404
    assert c.get("/orgs/o1/patients", headers=token(db, "none")).status_code == 403


# ---------- khu quản trị. Database có đúng bộ kiểm tra tài liệu của hệ thống ($jsonSchema)

NOW = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
KNOWN_SYS = mask_of(REG["roles"]["sys_admin"])
FULL = 0x80FFFF


@pytest.fixture()
def adm():
    cl = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    cl.drop_database(DB)
    d = cl[DB]
    with open(os.path.join(ROOT, "seed", "validators.json"), encoding="utf-8") as f:
        rules = json.load(f)
    for c in ("users", "organizations", "audit_logs", "jobs", "models", "support_grants"):
        d.create_collection(c, validator={"$jsonSchema": rules[c]}, validationLevel="strict")
    roles = {r: mask_of(names) for r, names in REG["roles"].items()}
    d.roles.insert_many([{"_id": r, "mask": Int64(m)} for r, m in roles.items()])
    d.organizations.insert_many([{"_id": o, "name": o, "status": "active", "feature_mask": Int64(FULL), "share_aggregate": True, "updated_at": NOW} for o in ("o1", "o2")])

    def user(i, org, *names, grant=0, deny=0, **kw):
        m = grant
        for n in names:
            m |= roles[n]
        return {"_id": i, "org_id": org, "email": f"{i}@demo.invalid", "roles": list(names), "grant_mask": Int64(grant), "deny_mask": Int64(deny), "password_hash": "SECRET",
                "effective_mask": Int64(m & ~deny & (FULL if org else ~0)), "perm_version": 1, "status": "active", "totp_enrolled": True, "failed_logins": 0, "updated_at": NOW, **kw}
    d.users.insert_many([user("sys", None, "sys_admin"), user("sys2", None, "sys_admin"), user("boss", "o1", "doctor", "org_admin"), user("clerk", "o1", "org_admin"),
                         user("doc", "o1", "doctor"), user("tech", "o1", "technician"), user("boss2", "o2", "doctor", "org_admin")])
    d.models.insert_many([{"_id": i, "onnx_sha256": "a" * 64, "data_version": "dv", "metrics": {}, "status": s, "uploaded_by": "sys2", "activated_by": "sys", "simulated": sim, "onnx_file": f}
                          for i, s, sim, f in (("m:1", "active", False, "m.onnx"), ("m:sim", "retired", True, None))])

    def job(i, status, age_h, took_s=None, images=("i1", "i2"), **kw):
        at = NOW - timedelta(hours=age_h)
        return {"_id": i, "type": "infer", "org_id": "o1", "user_id": "doc", "case_id": "CASE-SECRET", "image_ids": list(images), "model_version": "m:1", "status": status,
                "progress": 0.0, "error": None, "results": [], "simulated": False, "created_at": at, "updated_at": at, "finished_at": at + timedelta(seconds=took_s) if took_s else None, **kw}
    d.jobs.insert_many([
        job("j_wait", "queued", 1), job("j_ok", "succeeded", 2, 4), job("j_ok2", "succeeded", 3, 6, org_id="o2"),
        job("j_bad", "failed", 4, 10, error="1 ảnh lỗi", results=[{"image_id": "i1", "error": None}, {"image_id": "i2", "error": "timed_out"}]),
        job("j_sim", "failed", 5, 60, error="hết giờ", simulated=True), job("j_old", "succeeded", 24 * 40, 1)])
    yield d
    cl.drop_database(DB)


class Q:
    def __init__(self, broken=False):
        self.sent, self.broken = [], broken

    def send(self, messages):
        if self.broken:
            raise RuntimeError("hỏng")
        self.sent += messages

    def stats(self):
        return {"kind": "local", "waiting": 2, "running": 1, "dead": 0}


def web(db, queue=None, redis="", **kw):
    c = TestClient(create_app(MONGO_URI, DB, redis, queue=queue, **kw), base_url="http://localhost")

    def call(who, method, path, **body):
        return c.request(method, path, headers=token(db, who), **({"json": body} if body else {}))
    return call


def test_admin_routes_need_their_own_permission(adm):
    """Mỗi route chỉ mở cho đúng bit của nó: chỉ có bit đó thì vào được, có mọi bit trừ nó thì không."""
    call = web(adm)
    every = sum(BIT.values())
    for path, bits in {"/admin/system": ["SYSTEM_STATS_VIEW"], "/admin/data": ["SYSTEM_STATS_VIEW"], "/admin/jobs": ["JOB_ADMIN"], "/admin/orgs": ["ORG_MANAGE"], "/admin/security": ["AUDIT_VIEW_ALL"],
                       "/admin/users": ["ORG_USER_MANAGE", "ORG_MANAGE"], "/admin/audit": ["AUDIT_VIEW_ORG", "AUDIT_VIEW_ALL"]}.items():
        for m, want in [*((BIT[b], 200) for b in bits), (every & ~mask_of(bits), 403), (0, 403)]:
            adm.users.update_one({"_id": "doc"}, {"$set": {"effective_mask": Int64(m)}})
            assert call("doc", "GET", path).status_code == want, (path, hex(m))
    adm.users.update_one({"_id": "doc"}, {"$set": {"effective_mask": Int64(every & ~BIT["JOB_ADMIN"] & ~BIT["ORG_MANAGE"] & ~BIT["ORG_USER_MANAGE"])}})
    assert [call("doc", *r).status_code for r in (("POST", "/admin/jobs/j_wait/cancel"), ("POST", "/admin/jobs/j_bad/retry"))] == [403, 403]
    assert call("doc", "PATCH", "/admin/users/tech", perm_version=1, status="disabled").status_code == 403
    assert call("doc", "PATCH", "/admin/orgs/o1", version=1.0, status="locked").status_code == 403
    assert adm.audit_logs.count_documents({}) == 0


def test_admin_answers_hold_no_patient_data_or_secrets(adm):
    call = web(adm, Q())
    for path in ("/admin/system", "/admin/jobs", "/admin/users", "/admin/orgs", "/admin/security", "/admin/audit", "/admin/data"):
        r = call("sys", "GET", path)
        assert r.status_code == 200, r.text
        assert not [x for x in ("SECRET", "@demo", "i1", "email") if x in r.text], path


def test_org_admin_sees_and_changes_only_own_org(adm):
    call = web(adm)
    r = call("boss", "GET", "/admin/users").json()
    assert {u["org_id"] for u in r["users"]} == {"o1"} and [o["id"] for o in r["orgs"]] == ["o1"]
    assert {u["id"] for u in call("sys", "GET", "/admin/users").json()["users"]} >= {"sys", "boss2", "doc"}
    assert call("boss", "PATCH", "/admin/users/boss2", perm_version=1, status="disabled").status_code == 404
    assert call("boss", "PATCH", "/admin/users/sys", perm_version=1, status="disabled").status_code == 404
    call("sys", "PATCH", "/admin/users/boss2", perm_version=1, deny=["CASE_READ"])
    assert call("boss", "GET", "/admin/audit").json()["total"] == 0 and call("boss2", "GET", "/admin/audit").json()["total"] == 1
    assert call("boss", "GET", "/admin/audit?org=o2").json()["total"] == 0
    r = call("sys", "GET", "/admin/audit").json()
    assert r["orgs"] == ["o2"] and r["filtered"] is False and r["simulated"] == 0
    assert call("sys", "GET", "/admin/audit?org=o2").json()["filtered"] is True


def test_jobs_name_the_sender(adm):
    adm.users.update_one({"_id": "doc"}, {"$set": {"display_name": "Đặng Văn Hùng"}})
    r = web(adm, Q())("sys", "GET", "/admin/jobs").json()
    assert r["names"] == {"doc": "Đặng Văn Hùng"} and {j["user"] for j in r["recent"]} == {"doc"}


def test_audit_names_people_and_finds_them_by_name(adm):
    call = web(adm)
    adm.users.update_one({"_id": "boss"}, {"$set": {"display_name": "Lê Minh Châu"}})
    adm.users.update_one({"_id": "boss2"}, {"$set": {"display_name": "Vũ Thanh Hà"}})
    call("boss", "PATCH", "/admin/users/tech", perm_version=1, deny=["CASE_READ"])
    r = call("boss", "GET", "/admin/audit").json()
    assert r["names"] == {"boss": "Lê Minh Châu"} and r["rows"][0]["actor"] == "boss"          # mã vẫn còn; tech chưa có tên
    assert [call("boss", "GET", f"/admin/audit?who={w}").json()["total"] for w in ("minh châu", "LE MINH", "tech", "Thanh Hà", ".*")] == [1, 1, 1, 0, 0]
    assert call("boss2", "GET", "/admin/audit?who=Châu").json() | {"actions": 0} == call("boss2", "GET", "/admin/audit?who=khong-co").json() | {"actions": 0}          # đơn vị khác: không lộ có người tên đó


@pytest.mark.parametrize("who,uid,change,code,why", [
    ("boss", "boss", {"roles": ["org_admin"]}, 403, "self_change"),
    ("sys", "sys", {"status": "disabled"}, 403, "self_change"),
    ("boss", "doc", {"roles": ["sys_admin"]}, 403, "role_not_assignable"),
    ("sys", "doc", {"roles": ["doctor", "sys_admin"]}, 403, "role_not_assignable"),
    ("boss", "doc", {"roles": []}, 403, "role_not_assignable"),
    ("boss", "doc", {"grant": ["JOB_ADMIN"]}, 403, "grant_outside_org_grantable"),
    ("boss", "doc", {"grant": ["CROSS_ORG_AGGREGATE"]}, 403, "grant_outside_org_grantable"),
    ("clerk", "tech", {"grant": ["REPORT_GENERATE"]}, 403, "grant_bits_not_held"),
    ("sys", "tech", {"grant": ["REPORT_GENERATE"]}, 403, "grant_bits_not_held"),
    ("sys", "sys2", {"deny": ["JOB_ADMIN"]}, 403, "system_account"),
    ("boss", "doc", {"deny": ["KHONG_CO"]}, 422, "unknown_permission"),
    ("boss", "doc", {"perm_version": 7, "deny": ["CASE_READ"]}, 409, "concurrent_change"),
])
def test_escalation_is_refused(adm, who, uid, change, code, why):
    before = adm.users.find_one({"_id": uid})
    r = web(adm)(who, "PATCH", f"/admin/users/{uid}", **{"perm_version": 1, **change})
    assert (r.status_code, r.json()["detail"]) == (code, why)
    assert adm.users.find_one({"_id": uid}) == before and adm.audit_logs.count_documents({}) == 0


def test_change_user_recomputes_logs_and_revokes(adm):
    call = web(adm)
    old = token(adm, "tech")
    r = call("boss", "PATCH", "/admin/users/tech", perm_version=1, roles=["technician"], grant=["REPORT_GENERATE", "CASE_DELETE"], deny=["CASE_DELETE", "IMAGE_VIEW"])
    assert r.json() == {"id": "tech", "perm_version": 2}
    u = adm.users.find_one({"_id": "tech"})
    assert int(u["effective_mask"]) == (0xB7 | BIT["REPORT_GENERATE"]) & ~BIT["IMAGE_VIEW"]          # chặn thắng cấp thêm
    row = call("boss", "GET", "/admin/audit").json()["rows"][0]
    assert (row["actor"], row["target"], row["org"], row["action"]) == ("boss", "tech", "o1", "user.permission_change")
    assert {"field": "effective_mask", "added": ["REPORT_GENERATE"], "removed": ["IMAGE_VIEW"]} in row["changes"] and "roles" not in [c["field"] for c in row["changes"]]
    c = TestClient(create_app(MONGO_URI, DB, ""))
    assert c.get("/me", headers=old).json()["detail"] == "perm_stale"
    assert call("boss", "PATCH", "/admin/users/tech", perm_version=2, status="active").json()["perm_version"] == 2          # không đổi gì thì không ghi
    assert adm.audit_logs.count_documents({}) == 1
    assert call("boss", "PATCH", "/admin/users/tech", perm_version=2, status="disabled").status_code == 200
    assert c.get("/me", headers=token(adm, "tech")).json()["detail"] == "user_disabled"
    assert adm.audit_logs.count_documents({"action": "user.status_change"}) == 1


def test_a_failed_log_undoes_the_change(adm):
    adm.command("collMod", "audit_logs", validator={"khong_co": {"$exists": True}})
    with pytest.raises(Exception, match="validation"):
        web(adm)("boss", "PATCH", "/admin/users/tech", perm_version=1, deny=["CASE_READ"])
    assert adm.users.find_one({"_id": "tech"})["perm_version"] == 1


def test_org_feature_off_removes_it_from_everyone(adm):
    call = web(adm)
    o = call("sys", "GET", "/admin/orgs").json()["orgs"][0]
    assert (o["id"], o["users"], o["active_users"]) == ("o1", 4, 4)
    keep = [f for f in o["features"] if f != "IMAGE_DOWNLOAD_ORIGINAL"]
    assert call("sys", "PATCH", "/admin/orgs/o1", version=o["version"], features=keep).status_code == 200
    got = {u["_id"]: (bool(int(u["effective_mask"]) & 0x40), u["perm_version"]) for u in adm.users.find()}
    assert (got["doc"], got["boss"], got["tech"], got["boss2"]) == ((False, 2), (False, 2), (False, 1), (True, 1))          # quyền không đổi thì không phải đăng nhập lại
    assert call("sys", "PATCH", "/admin/orgs/o1", version=o["version"], features=o["features"]).json()["detail"] == "concurrent_change"
    v = call("sys", "GET", "/admin/orgs").json()["orgs"][0]["version"]
    assert call("sys", "PATCH", "/admin/orgs/o1", version=v, features=[*keep, "MODEL_ACTIVATE"]).json()["detail"] == "feature_not_allowed"
    assert call("sys", "PATCH", "/admin/orgs/o1", version=v, features=o["features"]).status_code == 200
    assert int(adm.users.find_one({"_id": "doc"})["effective_mask"]) == 0x1FF7
    assert [c for r in call("sys", "GET", "/admin/audit").json()["rows"] for c in r["changes"]] == [
        {"field": "feature_mask", "added": ["IMAGE_DOWNLOAD_ORIGINAL"], "removed": []}, {"field": "feature_mask", "added": [], "removed": ["IMAGE_DOWNLOAD_ORIGINAL"]}]


@needs_redis
def test_locked_org_is_shut_at_once_even_with_cache(adm, rds):
    call = web(adm, redis=REDIS_URL, dev_login=True)
    old = token(adm, "doc")
    c = TestClient(create_app(MONGO_URI, DB, REDIS_URL, dev_login=True), base_url="http://localhost")
    assert c.get("/me", headers=old).status_code == 200 and rds.exists("perm:doc")
    v = call("sys", "GET", "/admin/orgs").json()["orgs"][0]["version"]
    assert call("sys", "PATCH", "/admin/orgs/o1", version=v, status="locked").json() == {"id": "o1", "users": 4}
    assert c.get("/me", headers=old).json()["detail"] == "org_locked" and c.get("/me", headers=token(adm, "doc")).json()["detail"] == "org_locked"
    assert c.post("/dev/login", json={"user_id": "doc"}).status_code == 404 and "doc" not in [u["id"] for u in c.get("/dev/users").json()]
    assert c.get("/me", headers=token(adm, "boss2")).status_code == 200
    v = call("sys", "GET", "/admin/orgs").json()["orgs"][0]["version"]
    assert call("sys", "PATCH", "/admin/orgs/o1", version=v, status="active").status_code == 200
    assert c.get("/me", headers=token(adm, "doc")).status_code == 200


@needs_redis
def test_a_change_counts_at_once_whatever_the_cache_does(adm, rds, monkeypatch):
    from services.api.app import access as a
    from services.api.app.cache import Cache
    app = create_app(MONGO_URI, DB, REDIS_URL, dev_login=True)
    c, call = TestClient(app, base_url="http://localhost"), web(adm, redis=REDIS_URL)
    old, real = token(adm, "doc"), Cache.set_json

    def late(self, key, value, ttl):                                                    # quyền đổi đúng lúc đang ghi cache
        monkeypatch.setattr(Cache, "set_json", real)
        assert call("boss", "PATCH", "/admin/users/doc", perm_version=1, status="disabled").status_code == 200
        real(self, key, value, ttl)
    monkeypatch.setattr(Cache, "set_json", late)
    assert c.get("/me", headers=old).json()["detail"] == "user_disabled" and not rds.exists("perm:doc")
    assert c.get("/me", headers=old).status_code == 401
    # Redis lỗi đúng lúc phải xóa key: tiến trình này xóa bù trước khi đọc lại
    boss, tech = token(adm, "boss"), token(adm, "tech")
    assert c.get("/me", headers=tech).status_code == 200 and rds.exists("perm:tech")
    app.state.cache._failed()
    assert c.patch("/admin/users/tech", headers=boss, json={"perm_version": 1, "status": "disabled"}).status_code == 200
    assert rds.exists("perm:tech")
    app.state.cache.down_until = 0
    assert c.get("/me", headers=tech).status_code == 401
    # cache của tiến trình khác còn quyền cũ: yêu cầu làm thay đổi dữ liệu vẫn đọc MongoDB
    assert c.get("/me", headers=boss).status_code == 200
    adm.users.update_one({"_id": "boss"}, {"$set": {"status": "disabled"}})
    assert c.patch("/admin/users/tech", headers=boss, json={"perm_version": 2, "status": "active"}).json()["detail"] == "user_disabled"
    assert a.KNOWN == sum(BIT.values())


def test_a_revoked_admin_cannot_finish_a_change(adm, monkeypatch):
    """Bị khóa sau khi đã qua bước kiểm quyền thì việc đang làm bị từ chối. Hai quản trị khóa nhau thì chỉ một người thành công."""
    from services.api.app import access as a
    from services.api.app.main import User
    from services.api.app.registry import Refused
    sys, sys2 = (User(i, None, mask_of(REG["roles"]["sys_admin"]), 1) for i in ("sys", "sys2"))
    with ThreadPoolExecutor(2) as pool:
        for _ in range(5):
            adm.users.update_many({"_id": {"$in": ["sys", "sys2"]}}, {"$set": {"status": "active", "perm_version": 1}})
            both = [pool.submit(a.change_user, adm, who, {}, uid, NOW, 1, status="disabled") for who, uid in ((sys, "sys2"), (sys2, "sys"))]
            assert sorted(type(f.exception()).__name__ for f in both) == ["NoneType", "Refused"]
            assert adm.users.count_documents({"_id": {"$in": ["sys", "sys2"]}, "status": "active"}) == 1
    adm.users.update_one({"_id": "sys"}, {"$set": {"status": "disabled", "perm_version": 1}})
    from services.api.app import ops
    version = adm.organizations.find_one({"_id": "o1"})["updated_at"].replace(tzinfo=timezone.utc).timestamp()
    for work in (lambda: a.change_org(adm, sys, "o1", NOW, version, status="locked"), lambda: ops.cancel(adm, sys, "j_wait", NOW), lambda: ops.reopen(adm, sys, "j_bad", NOW)):
        with pytest.raises(Refused, match="perm_stale"):
            work()
    assert adm.organizations.find_one({"_id": "o1"})["status"] == "active" and adm.jobs.find_one({"_id": "j_wait"})["status"] == "queued"


def test_a_change_during_a_feature_change_starts_over(adm):
    """Hai người đổi tính năng và đổi quyền cùng lúc: quyền sau cùng luôn khớp tính năng sau cùng."""
    from services.api.app import access as a
    from services.api.app.main import User
    sys, boss = User("sys", None, KNOWN_SYS, 1), User("boss", "o1", int(adm.users.find_one({"_id": "boss"})["effective_mask"]), 1)
    real, off = a.role_masks, FULL & ~BIT["REPORT_GENERATE"]
    hit = []

    def slow(db, session=None):
        if not hit:
            hit.append(1)
            a.change_org(db, sys, "o1", NOW + timedelta(seconds=1), NOW.replace(tzinfo=timezone.utc).timestamp(), features=off)
        return real(db, session)
    a.role_masks = slow
    try:
        with pytest.raises(a.Refused, match="perm_stale"):                               # quyền của chính người làm cũng vừa đổi
            a.change_user(adm, boss, {"org_id": "o1"}, "tech", NOW, 1, grant=BIT["REPORT_GENERATE"])
        hit.clear()
        now = adm.organizations.find_one({"_id": "o1"})["updated_at"].replace(tzinfo=timezone.utc).timestamp()
        off = FULL & ~BIT["IMAGE_VIEW"]
        real_org = a.change_org

        def once(db, session=None):
            if not hit:
                hit.append(1)
                real_org(db, sys, "o1", NOW + timedelta(seconds=2), now, features=off)
            return real(db, session)
        a.role_masks = once
        a.change_user(adm, User("sys2", None, KNOWN_SYS, 1), {}, "tech", NOW, None, deny=BIT["CASE_READ"])
    finally:
        a.role_masks = real
    assert int(adm.users.find_one({"_id": "tech"})["effective_mask"]) == mask_of(REG["roles"]["technician"]) & off & ~BIT["CASE_READ"]


def test_rights_rules_that_are_easy_to_lose(adm):
    call = web(adm)
    adm.users.update_one({"_id": "doc"}, {"$set": {"grant_mask": Int64(1 << 23), "effective_mask": Int64(0x1FF7 | 1 << 23)}})
    assert call("boss", "PATCH", "/admin/users/doc", perm_version=1, grant=[]).json()["detail"] == "grant_outside_org_grantable"          # không gỡ quyền do hệ thống cấp
    seen = {who: call(who, "GET", "/admin/users").json() for who in ("boss", "clerk", "sys")}
    assert "REPORT_GENERATE" in seen["boss"]["grantable"] and "REPORT_GENERATE" not in seen["clerk"]["grantable"] and "REPORT_GENERATE" in seen["clerk"]["removable"]
    assert not {"JOB_ADMIN", "CROSS_ORG_AGGREGATE"} & set(seen["sys"]["grantable"] + seen["sys"]["removable"])
    o = call("sys", "GET", "/admin/orgs").json()["orgs"][0]
    assert call("sys", "PATCH", "/admin/orgs/o1", version=o["version"], features=[f for f in o["features"] if f != "IMAGE_VIEW"]).status_code == 200
    call = web(adm)
    assert call("boss", "PATCH", "/admin/users/tech", perm_version=2, grant=["REPORT_GENERATE"]).status_code == 200
    assert not int(adm.users.find_one({"_id": "tech"})["effective_mask"]) & BIT["IMAGE_VIEW"]                                              # tính năng đã tắt thì vai trò không mang lại
    adm.users.update_one({"_id": "tech"}, {"$set": {"status": "invited"}})
    assert call("boss", "PATCH", "/admin/users/tech", perm_version=3, status="active").json()["detail"] == "account_invited"
    adm.users.update_one({"_id": "tech"}, {"$set": {"status": "active"}})
    assert call("boss", "PATCH", "/admin/users/tech", perm_version=3, roles=["doctor", "doctor", "technician"]).status_code == 200
    assert adm.users.find_one({"_id": "tech"})["roles"] == ["doctor", "technician"]
    assert call("sys", "PATCH", "/admin/users/sys2", perm_version=1, status="disabled").status_code == 200                                 # khóa được quản trị hệ thống khác
    for body, want in (({"grant_mask": -1}, 403), ({"deny_mask": -1}, 403), ({"deny_mask": 1 << 62}, 422), ({"deny_mask": 1 << 70}, 422)):
        assert call("boss", "POST", "/orgs/o1/users/tech/permissions", **body).status_code == want, body


def test_org_lock_revokes_tokens_and_is_logged(adm):
    call = web(adm)
    v = call("sys", "GET", "/admin/orgs").json()["orgs"][0]["version"]
    call("sys", "PATCH", "/admin/orgs/o1", version=v, status="locked")
    assert [u["perm_version"] for u in adm.users.find({"org_id": "o1"})] == [2] * 4 and adm.users.find_one({"_id": "boss2"})["perm_version"] == 1
    assert call("sys", "GET", "/admin/audit").json()["rows"][0]["changes"] == [{"field": "status", "from": "active", "to": "locked"}]


def test_job_numbers(adm):
    call = web(adm)
    r = call("sys", "GET", "/admin/jobs?days=30").json()
    assert (r["total"], r["simulated"], r["images"], r["by_status"]) == (5, 1, 10, {"queued": 1, "succeeded": 2, "failed": 2})
    assert sum(d[s] for d in r["per_day"] for s in ("queued", "succeeded", "failed")) == 5 and len(r["per_day"]) in (31, 32)
    assert r["p50_s"] in (6, 10) and r["p95_s"] == 60                                   # job chưa xong không kéo số xuống
    assert {o["org"]: (o["jobs"], o["failed"]) for o in r["orgs"]} == {"o1": (4, 2), "o2": (1, 0)}
    assert {j["id"]: j["can"] for j in r["recent"]} == {"j_wait": "cancel", "j_ok": None, "j_ok2": None, "j_bad": "retry", "j_sim": None}
    assert next(j for j in r["recent"] if j["id"] == "j_bad")["reasons"] == ["timed_out"]
    assert [j["id"] for j in call("sys", "GET", "/admin/jobs?org=o2&status=succeeded").json()["recent"]] == ["j_ok2"]
    adm.jobs.update_one({"_id": "j_ok"}, {"$set": {"created_at": NOW - timedelta(days=5), "queued_at": NOW - timedelta(hours=2)}})
    r = call("sys", "GET", "/admin/jobs?days=30").json()
    assert next(j for j in r["recent"] if j["id"] == "j_ok")["took_s"] == 4 and r["p95_s"] == 60          # job chạy lại tính từ lần gửi sau
    adm.jobs.delete_many({})
    empty = call("sys", "GET", "/admin/jobs?days=7").json()
    assert (empty["total"], empty["p50_s"], empty["recent"]) == (0, None, [])


def test_cancel_and_retry_a_job(adm):
    q = Q()
    call = web(adm, q)
    assert call("sys", "POST", "/admin/jobs/j_wait/cancel").json()["status"] == "cancelled"
    assert call("sys", "POST", "/admin/jobs/j_wait/cancel").json()["detail"] == "job_changed"
    assert call("sys", "POST", "/admin/jobs/j_sim/retry").json()["detail"] == "simulated_job"
    assert call("sys", "POST", "/admin/jobs/nope/retry").status_code == 404
    assert call("sys", "POST", "/admin/jobs/j_bad/retry").json() == {"id": "j_bad", "status": "queued", "images": 1}
    assert q.sent == [{"job_id": "j_bad", "image_id": "i2", "model_version": "m:1"}]          # ảnh đã xong không chạy lại
    j = adm.jobs.find_one({"_id": "j_bad"})
    assert j["queued_at"] > NOW
    assert (j["status"], j["progress"], j["error"], j["results"]) == ("queued", 0.5, None, [{"image_id": "i1", "error": None}])
    assert [a["action"] for a in adm.audit_logs.find().sort("_id", 1)] == ["job.cancel", "job.retry"]
    adm.jobs.update_one({"_id": "j_wait"}, {"$set": {"model_version": "m:sim"}})
    assert call("sys", "POST", "/admin/jobs/j_wait/retry").json()["detail"] == "model_not_servable"


@needs_redis
def test_cancel_clears_the_cached_job_and_the_waiting_count(adm, rds):
    call = web(adm, Q(), redis=REDIS_URL)
    for k in rds.scan_iter("live:*"):
        rds.delete(k)
    adm.jobs.update_one({"_id": "j_bad"}, {"$set": {"task": "gradcam"}})
    assert call("sys", "POST", "/admin/jobs/j_wait/cancel").status_code == 200 and call("sys", "POST", "/admin/jobs/j_wait/retry").status_code == 202
    assert call("doc", "GET", "/jobs/j_wait").json()["status"] == "queued"
    adm.users.update_one({"_id": "doc"}, {"$set": {"effective_mask": Int64(sum(BIT.values()))}})
    rds.delete("perm:doc")
    assert call("doc", "GET", "/orgs/o1/live").json()["waiting"] == 0                   # hủy trừ 2 ảnh, chạy lại cộng 2 ảnh
    assert call("sys", "POST", "/admin/jobs/j_wait/cancel").status_code == 200
    assert call("doc", "GET", "/jobs/j_wait").json()["status"] == "cancelled"
    q = Q()
    assert web(adm, q)("sys", "POST", "/admin/jobs/j_bad/retry").status_code == 202 and q.sent[0]["task"] == "gradcam"


def test_retry_with_a_dead_queue_leaves_the_job_failed(adm):
    assert web(adm)("sys", "POST", "/admin/jobs/j_bad/retry").json()["detail"] == "queue_unavailable"
    assert adm.jobs.find_one({"_id": "j_bad"})["error"] == "1 ảnh lỗi"
    assert web(adm, Q(broken=True))("sys", "POST", "/admin/jobs/j_bad/retry").status_code == 503
    j = adm.jobs.find_one({"_id": "j_bad"})
    assert (j["status"], j["error"]) == ("failed", "enqueue_failed")


def test_system_tells_off_from_broken(adm):
    def state(**kw):
        return {p["id"]: p for p in web(adm, **kw)("sys", "GET", "/admin/system").json()["parts"]}
    p = state()
    assert {k: v["state"] for k, v in p.items()} == {"mongo": "ok", "redis": "off", "queue": "off", "storage": "off", "model": "ok"}
    assert state(redis="redis://127.0.0.1:1/0")["redis"] == {"id": "redis", "state": "down"}
    assert state(queue=Q())["queue"] == {"id": "queue", "state": "ok", "kind": "local", "waiting": 2, "running": 1, "dead": 0}
    assert state(queue=object())["queue"]["state"] == "down" and state(storage=Links())["storage"]["state"] == "set"
    adm.models.update_one({"_id": "m:1"}, {"$set": {"simulated": True}})
    assert state()["model"]["state"] == "limited"
    real = LocalQueue(lambda e: {"batchItemFailures": []}, workers=1)
    assert real.stats() == {"kind": "local", "waiting": 0, "running": 0, "dead": 0}
    real.close()


def test_security_checks_find_what_is_wrong(adm):
    call = web(adm, dev_login=False)

    def bad():
        return {c["id"]: c["who"] for c in call("sys", "GET", "/admin/security").json()["checks"] if c["state"] != "ok"}
    assert bad() == {"no_rate_limit": ["Redis"]}
    adm.support_grants.insert_many([{"user_id": u, "org_id": "o1", "mask": Int64(1), "reason": "xem lỗi", "granted_by": "boss", "created_at": NOW, "expires_at": NOW + timedelta(hours=h)} for u, h in (("sys", 1), ("sys2", -1))])
    adm.users.update_one({"_id": "sys"}, {"$set": {"display_name": "Nguyễn Văn An"}})
    r = call("sys", "GET", "/admin/security").json()
    assert [g["user"] for g in r["support"]] == ["sys"] and r["names"] == {"sys": "Nguyễn Văn An"}
    adm.users.update_one({"_id": "doc"}, {"$set": {"effective_mask": Int64(0x1FF7 | BIT["JOB_ADMIN"]), "totp_enrolled": False}})
    adm.users.update_one({"_id": "tech"}, {"$set": {"grant_mask": Int64(1 << 23), "effective_mask": Int64(0xB7 | 1 << 23), "failed_logins": 6, "totp_enrolled": False}})
    adm.users.update_one({"_id": "sys2"}, {"$set": {"status": "disabled"}})
    adm.users.update_one({"_id": "boss2"}, {"$set": {"status": "disabled"}})
    adm.models.update_one({"_id": "m:1"}, {"$set": {"uploaded_by": "sys"}})
    assert bad() == {"mask_mismatch": ["doc"], "system_bits_outside_role": ["doc"], "unapproved_system_grant": ["tech"], "model_same_person": ["m:1"], "few_system_admins": ["sys"],
                     "org_without_admin": ["o2"], "no_totp": ["doc"], "failed_logins": ["tech"], "no_rate_limit": ["Redis"]}
    log = {"org_id": "o1", "actor_id": "sys", "action": "user.grant_system", "target": "tech", "at": NOW}
    adm.audit_logs.insert_one({**log, "approved_by": "sys"})
    assert "unapproved_system_grant" in bad()                                           # tự duyệt không tính
    adm.audit_logs.insert_one({**log, "approved_by": "sys2"})
    assert "unapproved_system_grant" not in bad()


def test_audit_pages_and_filters(adm):
    adm.audit_logs.insert_many([{"org_id": "o1", "actor_id": "a.b" if i % 2 else "axb", "action": "job.cancel", "target": f"t{i}", "at": NOW + timedelta(seconds=i)} for i in range(60)])
    call = web(adm)
    a, b = (call("sys", "GET", f"/admin/audit?page={i}").json() for i in (0, 1))
    assert [len(a["rows"]), len(b["rows"]), a["total"], a["rows"][0]["target"], b["rows"][-1]["target"]] == [50, 10, 60, "t59", "t0"]
    assert call("sys", "GET", "/admin/audit?who=A.B").json()["total"] == 30             # chữ người dùng gõ không phải biểu thức
    assert call("sys", "GET", "/admin/audit?action=job.retry").json()["total"] == 0
    assert call("sys", "GET", "/admin/audit?who=%00").status_code == 422
    adm.audit_logs.insert_one({"org_id": "o1", "actor_id": "a", "action": "user.permission_change", "target": "t", "at": NOW + timedelta(days=1), "before": {"grant_mask": 0}, "after": {"grant_mask": 1}})
    assert call("sys", "GET", "/admin/audit").json()["rows"][0]["changes"] == [{"field": "grant_mask", "added": ["CASE_READ"], "removed": []}]


def test_data_overview(adm):
    adm.images.insert_many([{"_id": f"x{i}", "source": "s1", "status": s, "ingested_at": NOW} for i, s in enumerate(["ingested", "ingested", "excluded"])])
    adm.datasets.insert_one({"_id": "d", "name": "s2", "num_images": 9})
    adm.images.insert_many([{"_id": f"y{i}", "source": s, "status": t, "ingested_at": NOW, "dup_group": g, **({} if c is None else {"dup_summary": {"label_conflict": c}})}
                            for i, (s, t, g, c) in enumerate([("s4", "ingested", "g1", True), ("s3", "ingested", "g1", True), ("s3", "ingested", "g2", False), ("s4", "ingested", "g2", False),
                                                              ("s3", "ingested", "g3", None), ("s3", "excluded", "g3", None), ("s3", "ingested", "g4", False), ("s4", "deleted", "g4", False)])])
    adm.pipeline_runs.insert_many([{"kind": "bench", "experiment": "E3", "scale": "1x", "config": "duckdb", "seconds": s, "peak_rss_mb": 10 * s, "at": NOW, "batch": "b2"} for s in (1.0, 2.0, 9.0)]
                                  + [{"kind": "bench", "experiment": "E3", "scale": "1x", "config": "duckdb", "seconds": 50.0, "peak_rss_mb": 999, "wrong": 3, "at": NOW - timedelta(days=1), "batch": "b1"}])
    r = web(adm)("sys", "GET", "/admin/data").json()
    assert [(s["source"], s["images"], s["by_status"], s["declared"]) for s in r["sources"]] == [
        ("s1", 3, {"ingested": 2, "excluded": 1}, None), ("s2", 0, {}, 9), ("s3", 5, {"ingested": 4, "excluded": 1}, None), ("s4", 3, {"ingested": 2, "deleted": 1}, None)]
    assert r["duplicates"] == [{"sources": ["s3", "s4"], "groups": 2, "images": 4, "conflicts": 1}, {"sources": ["s3"], "groups": 1, "images": 2, "conflicts": None}]          # nhóm còn một ảnh thì không tính
    assert [(b["config"], b["runs"], b["median_s"], b["rss_mb"]) for b in r["bench"]] == [("duckdb", 3, 2.0, 90.0)]


def test_pipeline_history(adm):
    call = web(adm)
    adm.pipeline_runs.insert_one({"kind": "bench", "experiment": "E3", "seconds": 1.0, "at": NOW})
    assert call("sys", "GET", "/admin/pipeline").json() == {"total": 0, "steps": 0, "bad": 0, "first": None, "copied": None, "versions": 0, "older_versions": 0, "runs": []}

    def step(run, name, minute, status="succeeded", attempt=1, snap=1, **o):
        at = NOW + timedelta(minutes=minute)
        return {"_id": f"{run}/{name}/{minute}", "kind": "step", "run_id": run, "step": name, "attempt": attempt, "engine": "local", "status": status, "error": None, "started_at": at, "ended_at": at + timedelta(seconds=30),
                "seconds": 30.0, "cores": 8, "vcpu_hours": 0.5, "output_table": "local.t", "output_rows": 7, "output_snapshot": Int64(snap), "code_commit": "abc", "copied_at": NOW + timedelta(days=1), **o}
    adm.pipeline_runs.insert_many([
        step("a", "j6", 0, "failed", error="Py4JJavaError"), step("a", "j6", 1, attempt=2, snap=2**62 + 1), step("a", "j8", 2, code_commit="def"),
        step("b", "j6", 10, snap=5), step("b", "j7", 11, "stopped"), step("c", "j6", 20, snap=6), step("c", "j8", 21), step("d", "j8", 30),
        step("e", "j6", 40, snap=7), step("e", "j8", 41, "failed"), step("e", "j8", 42, attempt=2), step("e", "j6", 50, snap=8, engine="ec2"), step("e", "j8", 51, engine="ec2", vcpu_hours=None), step("e", "j6", 60, snap=9)])
    adm.data_versions.insert_many([{"_id": i, "created_at": NOW + timedelta(minutes=m, seconds=5), "manifest_snapshot": Int64(s)}
                                   for i, m, s in (("dv-cu", -60, 1), ("dv-a", 2, 2**62 + 1), ("dv-khac", 21, 99), ("dv-d", 30, 6), ("dv-e1", 41, 7), ("dv-e2", 51, 8))])
    r = call("sys", "GET", "/admin/pipeline").json()
    assert (r["total"], r["steps"], r["bad"], r["versions"], r["older_versions"]) == (5, 14, 3, 6, 1)
    assert [(x["id"], x["versions"], len(x["steps"])) for x in r["runs"]] == [("e", ["dv-e1", "dv-e2"], 6), ("d", ["dv-d"], 1), ("c", [], 2), ("b", [], 2), ("a", ["dv-a"], 3)]          # snapshot khác J6 của lần đó thì không nhận
    a, e = r["runs"][-1], r["runs"][0]
    assert e["engines"] == ["local", "ec2"] and e["vcpu_hours"] is None and a["engines"] == ["local"]
    assert a["commits"] == ["abc", "def"] and a["vcpu_hours"] == 1.5 and a["ended"] - a["started"] == 150
    assert [(s["step"], s["attempt"], s["status"], s["error"]) for s in a["steps"]] == [("j6", 1, "failed", "Py4JJavaError"), ("j6", 2, "succeeded", None), ("j8", 1, "succeeded", None)]
    assert "snapshot" not in str(r) and call("doc", "GET", "/admin/pipeline").status_code == 403
