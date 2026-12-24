"""Các route phục vụ trang web: đăng nhập giả lập, /me, danh sách bệnh nhân. Database riêng, số liệu bịa."""
import pytest
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo import MongoClient

from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI, token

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
    assert c.get("/me", headers={"Authorization": f"Bearer {t}"}).json() == {"id": "doc", "org_id": "o1", "permissions": ["CASE_READ", "RESULT_VIEW"]}
    assert c.post("/dev/login", json={"user_id": "off"}).status_code == 404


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


def test_patients(db):
    c = app()
    r = c.get("/orgs/o1/patients", headers=token(db, "doc"))
    assert r.json() == [{"case_id": "a-0", "visits": 3, "ga_weeks": 27.0}, {"case_id": "b-0", "visits": 2, "ga_weeks": 27.0}] and "SECRET" not in r.text
    assert len(c.get("/orgs/o1/patients?min_visits=1", headers=token(db, "doc")).json()) == 3
    assert c.get("/orgs/o2/patients", headers=token(db, "doc")).status_code == 404
    assert c.get("/orgs/o1/patients", headers=token(db, "none")).status_code == 403
