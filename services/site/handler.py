"""Trả tệp của trang web khi không có CloudFront: API Gateway gọi hàm này cho mọi đường dẫn ngoài /api/.

Tệp nằm sẵn trong gói của hàm (thư mục `site/`, chép từ web/out lúc deploy); tệp chữ có thêm bản nén `.gz`. Header bảo mật lấy từ biến môi trường HEADERS.
"""
import base64
import json
import os

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "site"))
TYPES = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "webp": "image/webp", "woff2": "font/woff2", "woff": "font/woff"}
HEADERS = json.loads(os.environ.get("HEADERS", "{}"))


def handler(event, context, root=ROOT):
    path = event.get("rawPath", "/").lstrip("/")
    # địa chỉ của một trang (không có đuôi tệp) dùng chung index.html, trình duyệt tự chọn trang
    name = path if "." in path.rsplit("/", 1)[-1] else "index.html"
    try:
        full = os.path.realpath(os.path.join(root, name))
    except ValueError:                                                    # ký tự không thể có trong tên tệp, ví dụ byte 0
        full = ""
    kind = name.rsplit(".", 1)[-1].lower()
    if not full.startswith(root + os.sep) or kind not in TYPES or not os.path.isfile(full):
        return {"statusCode": 404, "headers": {**HEADERS, "content-type": "text/plain; charset=utf-8", "cache-control": "no-store"}, "body": "Không có tệp này."}
    # tên tệp trong assets/ đổi theo nội dung nên trình duyệt giữ được mãi; các tệp khác phải hỏi lại
    head = {**HEADERS, "content-type": TYPES[kind], "vary": "accept-encoding",
            "cache-control": "public, max-age=31536000, immutable" if name.startswith("assets/") else "no-cache" if kind == "html" else "public, max-age=3600"}
    accept = {k.lower(): v for k, v in (event.get("headers") or {}).items()}.get("accept-encoding", "")
    if "gzip" in accept and os.path.isfile(full + ".gz"):
        full, head["content-encoding"] = full + ".gz", "gzip"
    with open(full, "rb") as f:
        return {"statusCode": 200, "headers": head, "body": base64.b64encode(f.read()).decode(), "isBase64Encoded": True}
