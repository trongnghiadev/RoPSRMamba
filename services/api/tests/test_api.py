import pytest
from fastapi.testclient import TestClient

from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, TEST_DB, needs_redis, token


def a_job(db, org, status="succeeded"):
    return db.jobs.find_one({"org_id": org, "status": status})["_id"]


def a_pred_image(db, org):
    return db.predictions.find_one({"org_id": org, "model_version": db.models.find_one({"status": "active"})["_id"]})["image_id"]


def test_doctor_reads_own_org(client, mongo):
    h = token(mongo, "usr_bs_rop_vl")
    j = a_job(mongo, "org_rop_vl")
    r = client.get(f"/jobs/{j}", headers=h)
    assert r.status_code == 200 and r.json()["_id"] == j
    img = a_pred_image(mongo, "org_rop_vl")
    r = client.get(f"/images/{img}/prediction", headers=h)
    assert r.status_code == 200 and r.json()["image_id"] == img
    r = client.get("/orgs/org_rop_vl/cases", headers=h)
    assert r.status_code == 200 and len(r.json()) == 20


def test_missing_result_view_is_403(client, mongo):
    h = token(mongo, "usr_test_admin_only")
    assert client.get(f"/jobs/{a_job(mongo, 'org_rop_vl')}", headers=h).status_code == 403
    assert client.get(f"/images/{a_pred_image(mongo, 'org_rop_vl')}/prediction", headers=h).status_code == 403
    assert client.get("/orgs/org_rop_vl/cases", headers=h).status_code == 200      # có CASE_READ


def test_other_org_is_404(client, mongo):
    h = token(mongo, "usr_bs_rop_vl")
    assert client.get(f"/jobs/{a_job(mongo, 'org_ostrava')}", headers=h).status_code == 404
    assert client.get(f"/images/{a_pred_image(mongo, 'org_ostrava')}/prediction", headers=h).status_code == 404
    assert client.get("/orgs/org_ostrava/cases", headers=h).status_code == 404
    assert client.get("/jobs/job_khong_ton_tai", headers=h).status_code == 404


def test_bad_or_missing_token_is_401(client, mongo):
    assert client.get("/orgs/org_rop_vl/cases").status_code == 401
    assert client.get("/orgs/org_rop_vl/cases", headers={"Authorization": "Bearer abc.def"}).status_code == 401
    assert client.get("/orgs/org_farfum/cases", headers=token(mongo, "usr_bs2_farfum")).json()["detail"] == "user_disabled"


def test_revoke_takes_effect_on_next_request(client, mongo):
    old = token(mongo, "usr_bs_shenzhen")
    j = a_job(mongo, "org_shenzhen")
    assert client.get(f"/jobs/{j}", headers=old).status_code == 200          # perm:{user} đã vào cache
    r = client.post("/orgs/org_shenzhen/users/usr_bs_shenzhen/permissions", headers=token(mongo, "usr_qt_shenzhen"),
                    json={"deny_mask": 1 << 7})                              # chặn RESULT_VIEW
    assert r.status_code == 200
    r = client.get(f"/jobs/{j}", headers=old)
    assert r.status_code == 401 and r.json()["detail"] == "perm_stale"
    assert client.get(f"/jobs/{j}", headers=token(mongo, "usr_bs_shenzhen")).status_code == 403
    assert mongo.audit_logs.count_documents({"target": "usr_bs_shenzhen", "action": "user.permission_change"}) == 1
    client.post("/orgs/org_shenzhen/users/usr_bs_shenzhen/permissions", headers=token(mongo, "usr_qt_shenzhen"), json={"deny_mask": 0})


def test_org_admin_cannot_grant_system_bits(client, mongo):
    h = token(mongo, "usr_qt_shenzhen")
    r = client.post("/orgs/org_shenzhen/users/usr_ktv_shenzhen/permissions", headers=h, json={"grant_mask": 1 << 23})
    assert r.status_code == 403
    r = client.post("/orgs/org_shenzhen/users/usr_bs_shenzhen/permissions", headers=h, json={"grant_mask": 0})
    assert r.status_code == 403                                   # không gỡ được bit 23 do quản trị hệ thống cấp
    r = client.post("/orgs/org_shenzhen/users/usr_qt_shenzhen/permissions", headers=h, json={"deny_mask": 0})
    assert r.status_code == 403 and r.json()["detail"] == "self_change"


@needs_redis
def test_cache_keys_and_hits(client, mongo, rds):
    h = token(mongo, "usr_bs_rop_vl")
    j = a_job(mongo, "org_rop_vl")
    client.get(f"/jobs/{j}", headers=h)
    assert 3500 < rds.ttl(f"job:{j}:v1") <= 3600                 # job đã xong: TTL 1 giờ
    assert rds.exists("perm:usr_bs_rop_vl") == 1 and rds.exists("cases:org_rop_vl:p1:v0") == 0
    client.get("/orgs/org_rop_vl/cases", headers=h)
    assert rds.exists("cases:org_rop_vl:p1:v0") == 1
    rds.incr("cases_ver:org_rop_vl")                            # tạo/sửa ca → key mới, không đọc trang cũ
    client.get("/orgs/org_rop_vl/cases", headers=h)
    assert rds.exists("cases:org_rop_vl:p1:v1") == 1
    assert all(k.count(":") >= 1 for k in rds.keys("*")) and all(rds.ttl(k) > 0 for k in rds.keys("*") if not k.startswith("cases_ver"))


@needs_redis
def test_dashboard_single_fill(client, mongo):
    h = token(mongo, "usr_qt_rop_vl")
    a = client.get("/orgs/org_rop_vl/dashboard", headers=h).json()
    b = client.get("/orgs/org_rop_vl/dashboard", headers=h).json()
    assert (a["cache"], b["cache"]) == ("fill", "hit") and a["data"] == b["data"]
    assert client.app.state.fills == 1


def test_rate_limit(mongo, rds):
    if rds is None:
        pytest.skip("Redis không truy cập được: rate limit cho qua")
    from services.api.tests.conftest import REDIS_URL
    c = TestClient(create_app(MONGO_URI, TEST_DB, REDIS_URL, rate_limit=5))
    h = token(mongo, "usr_bs_rop_vl")
    codes = [c.get("/orgs/org_rop_vl/cases", headers=h).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]


def test_redis_down_same_answers(mongo, client):
    """Redis không truy cập được → chậm hơn nhưng vẫn đúng, kể cả thu hồi quyền."""
    dead = TestClient(create_app(MONGO_URI, TEST_DB, "redis://127.0.0.1:1/0"))
    h = token(mongo, "usr_bs_rop_vl")
    j, img = a_job(mongo, "org_rop_vl"), a_pred_image(mongo, "org_rop_vl")
    for path in (f"/jobs/{j}", f"/images/{img}/prediction", "/orgs/org_rop_vl/cases"):
        assert dead.get(path, headers=h).json() == client.get(path, headers=h).json()
    assert dead.get(f"/jobs/{a_job(mongo, 'org_ostrava')}", headers=h).status_code == 404
    assert dead.get(f"/jobs/{j}", headers=token(mongo, "usr_test_admin_only")).status_code == 403
    assert dead.get("/orgs/org_rop_vl/dashboard", headers=token(mongo, "usr_qt_rop_vl")).json()["cache"] == "no_cache"
    old = token(mongo, "usr_bs_rop_vl")
    dead.post("/orgs/org_rop_vl/users/usr_bs_rop_vl/permissions", headers=token(mongo, "usr_qt_rop_vl"), json={"deny_mask": 1 << 7})
    assert dead.get(f"/jobs/{j}", headers=old).status_code == 401
    dead.post("/orgs/org_rop_vl/users/usr_bs_rop_vl/permissions", headers=token(mongo, "usr_qt_rop_vl"), json={"deny_mask": 1 << 6})
