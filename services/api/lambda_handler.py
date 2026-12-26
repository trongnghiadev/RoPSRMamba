"""Điểm vào của API trên Lambda, sau API Gateway (HTTP API). Đường dẫn công khai là /api/…, ứng dụng nhận phần sau /api.

Bí mật và địa chỉ nằm ở SSM: biến môi trường chỉ mang tên tham số (`MONGO_URI_PARAM`, `REDIS_URL_PARAM`, `API_TOKEN_SECRET_PARAM`).
Đọc một lần khi hàm khởi động; đổi giá trị trong SSM thì phải cho hàm khởi động lại.
"""
import os

from mangum import Mangum

FROM_SSM = ("MONGO_URI", "REDIS_URL", "API_TOKEN_SECRET")


def load_params(env, ssm=None):
    """Điền các biến còn thiếu từ SSM. Biến đã có sẵn (khi thử trên máy) thì giữ nguyên."""
    want = {env[f"{k}_PARAM"]: k for k in FROM_SSM if not env.get(k) and env.get(f"{k}_PARAM")}
    if want:
        if ssm is None:
            import boto3
            ssm = boto3.client("ssm")
        r = ssm.get_parameters(Names=list(want), WithDecryption=True)
        if r.get("InvalidParameters"):
            raise RuntimeError(f"thiếu tham số SSM: {', '.join(sorted(r['InvalidParameters']))}")
        env.update({want[p["Name"]]: p["Value"] for p in r["Parameters"]})
    # thiếu khóa ký thì mỗi bản sao của hàm tự sinh một khóa, token cấp ở bản này không dùng được ở bản kia
    if len(env.get("API_TOKEN_SECRET", "")) < 32:
        raise RuntimeError("API_TOKEN_SECRET phải có ít nhất 32 ký tự")


load_params(os.environ)
os.environ["ROP_API_AUTOSTART"] = "0"
from services.api.app.main import create_app  # noqa: E402

handler = Mangum(create_app(), lifespan="off", api_gateway_base_path="/api")
