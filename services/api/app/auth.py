"""Token của API. Trên máy: `/dev/login` cấp cho người dùng mô phỏng, không cần mật khẩu. Trên AWS: `/auth/token` đổi từ ID token của Cognito.
Token = base64url(JSON {sub, pv, exp}) + HMAC-SHA256. `pv` là perm_version lúc cấp token (đề tài §6.14)."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

SECRET = (os.environ.get("API_TOKEN_SECRET") or secrets.token_hex(32)).encode()
TOKEN_TTL_S = 900


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def mint(user_id, perm_version, ttl=TOKEN_TTL_S):
    body = _b64(json.dumps({"sub": user_id, "pv": perm_version, "exp": int(time.time()) + ttl}).encode())
    return body + "." + _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())


def gateway_claims(event):
    """Nội dung ID token mà API Gateway đã kiểm (JWT authorizer), hoặc None."""
    try:
        return event["requestContext"]["authorizer"]["jwt"]["claims"] or None
    except (KeyError, TypeError):
        return None


def verify(token):
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(sig, _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())):
            return None
        p = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return p if p["exp"] > time.time() else None
    except (ValueError, KeyError):
        return None
