"""Đăng nhập Cognito và điểm vào Lambda, gọi bằng đúng dạng sự kiện của API Gateway HTTP API (payload 2.0).
Dùng database nháp `rop_lambda_test`, không cần dump."""
import json
import os

import pytest
from bson.int64 import Int64
from mangum import Mangum
from pymongo import MongoClient

from services.api.app import auth
from services.api.app.main import create_app
from services.api.tests.conftest import MONGO_URI

DB = "rop_lambda_test"

COGNITO = {"client_id": "client1", "domain": "https://rop-test.auth.ap-south-1.amazoncognito.com"}
DOCTOR = "usr_bs_rop_vl"


def event(method, path, claims=None, headers=None, body=None):
    ctx = {"http": {"method": method, "path": path, "protocol": "HTTP/1.1", "sourceIp": "203.0.113.9", "userAgent": "t"}, "stage": "$default", "requestId": "r"}
    if claims is not None:
        ctx["authorizer"] = {"jwt": {"claims": claims, "scopes": None}}
    return {"version": "2.0", "routeKey": "$default", "rawPath": path, "rawQueryString": "", "headers": {"host": "x.execute-api", **(headers or {})},
            "requestContext": ctx, "body": body, "isBase64Encoded": False}


def id_claims(**over):
    return {"token_use": "id", "aud": "client1", "cognito:username": DOCTOR, "iss": "https://cognito-idp", **over}


@pytest.fixture()
def db():
    cl = MongoClient(MONGO_URI)
    cl.drop_database(DB)
    cl[DB].organizations.insert_one({"_id": "org_rop_vl", "status": "active"})
    cl[DB].users.insert_one({"_id": DOCTOR, "org_id": "org_rop_vl", "roles": ["doctor"], "effective_mask": Int64(1), "perm_version": 3, "status": "active"})
    yield cl[DB]
    cl.drop_database(DB)


@pytest.fixture()
def call(db):
    app = create_app(mongo_uri=MONGO_URI, mongo_db=DB, redis_url="", rate_limit=1000, dev_login=False, cognito=COGNITO)
    h = Mangum(app, lifespan="off", api_gateway_base_path="/api")

    def go(*a, **k):
        r = h(event(*a, **k), None)
        return r["statusCode"], json.loads(r["body"])
    return go


def test_sign_in_then_call_with_the_api_token(call):
    code, r = call("POST", "/api/auth/token", id_claims())
    assert code == 200 and r["user_id"] == DOCTOR and auth.verify(r["token"])["sub"] == DOCTOR
    code, me = call("GET", "/api/me", headers={"authorization": f"Bearer {r['token']}"})
    assert code == 200 and me["id"] == DOCTOR and me["org_id"] == "org_rop_vl"


@pytest.mark.parametrize("claims", [None, {}, id_claims(token_use="access"), id_claims(aud="client2"), {**id_claims(), "cognito:username": ""}, id_claims(**{"cognito:username": "usr_la"})])
def test_only_a_checked_id_token_for_this_client_signs_in(call, claims):
    assert call("POST", "/api/auth/token", claims) == (401, {"detail": "invalid_token"})


def test_caller_cannot_supply_claims_itself(call):
    """Header hay nội dung giả dạng kết quả kiểm của API Gateway không có tác dụng."""
    fake = json.dumps({"requestContext": {"authorizer": {"jwt": {"claims": id_claims()}}}})
    assert call("POST", "/api/auth/token", headers={"x-amzn-request-context": fake, "authorization": "Bearer x.y.z", "content-type": "application/json"}, body=fake)[0] == 401


def test_disabled_user_and_locked_org_cannot_sign_in(call, db):
    db.users.update_one({"_id": DOCTOR}, {"$set": {"status": "disabled"}})
    assert call("POST", "/api/auth/token", id_claims()) == (401, {"detail": "user_disabled"})
    db.users.update_one({"_id": DOCTOR}, {"$set": {"status": "active"}})
    db.organizations.update_one({"_id": "org_rop_vl"}, {"$set": {"status": "locked"}})
    assert call("POST", "/api/auth/token", id_claims()) == (401, {"detail": "org_locked"})


def test_changed_rights_need_a_new_token(call, db):
    """Đổi quyền thì token cũ hết hiệu lực ngay; đổi lại từ cùng ID token thì dùng tiếp được."""
    old = call("POST", "/api/auth/token", id_claims())[1]["token"]
    db.users.update_one({"_id": DOCTOR}, {"$inc": {"perm_version": 1}})
    assert call("GET", "/api/me", headers={"authorization": f"Bearer {old}"}) == (401, {"detail": "perm_stale"})
    new = call("POST", "/api/auth/token", id_claims())[1]["token"]
    assert call("GET", "/api/me", headers={"authorization": f"Bearer {new}"})[0] == 200


def test_cognito_mode_has_no_dev_login(call):
    assert call("GET", "/api/auth/config") == (200, {"mode": "cognito", **COGNITO})
    assert call("GET", "/api/dev/users")[0] == 404 and call("POST", "/api/dev/login", headers={"content-type": "application/json"}, body='{"user_id": "' + DOCTOR + '"}')[0] == 404


@pytest.mark.parametrize("path", ["/api/docs", "/api/redoc", "/api/openapi.json"])
def test_api_docs_are_closed_on_aws(call, path):
    assert call("GET", path)[0] == 404


def test_config_names_the_mode(db):
    from fastapi.testclient import TestClient
    for dev, mode in ((True, "dev"), (False, "off")):
        c = TestClient(create_app(mongo_uri=MONGO_URI, mongo_db=DB, redis_url="", dev_login=dev), base_url="http://localhost")
        assert c.get("/auth/config").json() == {"mode": mode} and c.post("/auth/token").status_code == 404


class Ssm:
    def __init__(self, **have):
        self.have, self.asked = have, []

    def get_parameters(self, Names, WithDecryption):
        assert WithDecryption
        self.asked = sorted(Names)
        return {"Parameters": [{"Name": n, "Value": self.have[n]} for n in Names if n in self.have], "InvalidParameters": [n for n in Names if n not in self.have]}


@pytest.fixture()
def load(monkeypatch):
    # nạp mô-đun một lần với giá trị giả: phần khởi động của nó cần đủ biến
    for k, v in {"API_TOKEN_SECRET": "s" * 32, "MONGO_URI": MONGO_URI, "REDIS_URL": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("ROP_API_AUTOSTART", os.environ.get("ROP_API_AUTOSTART", "0"))
    from services.api.lambda_handler import load_params
    return load_params


def test_params_come_from_ssm_but_not_over_given_values(load):
    env = {"MONGO_URI_PARAM": "/m", "REDIS_URL_PARAM": "/r", "API_TOKEN_SECRET_PARAM": "/s", "MONGO_URI": "san-co"}
    ssm = Ssm(**{"/r": "redis://x", "/s": "k" * 40})
    load(env, ssm)
    assert ssm.asked == ["/r", "/s"] and (env["MONGO_URI"], env["REDIS_URL"], env["API_TOKEN_SECRET"]) == ("san-co", "redis://x", "k" * 40)


def test_missing_param_or_short_secret_stops_the_start(load):
    with pytest.raises(RuntimeError, match="/s"):
        load({"API_TOKEN_SECRET_PARAM": "/s"}, Ssm())
    with pytest.raises(RuntimeError, match="32"):
        load({"API_TOKEN_SECRET": "ngan"}, Ssm())
