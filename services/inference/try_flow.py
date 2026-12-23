"""Chạy cả luồng dự đoán trên máy: POST /predict → hàng đợi → container suy luận → MongoDB → GET. Cần MongoDB, Redis của
prototype, dữ liệu và mô hình đã đăng ký. Dùng database riêng `rop_flow_test`, không đụng `rop_ops`.

    python -m services.inference.try_flow work/lake
"""
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone

os.environ.setdefault("ROP_API_AUTOSTART", "0")
from bson.int64 import Int64  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from services.api.app import auth  # noqa: E402
from services.api.app.main import create_app  # noqa: E402
from services.inference.try_container import TOL, Container, bronze, load_real, ok, prob, sample  # noqa: E402

MONGO = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
REDIS = os.environ.get("REDIS_TEST_URL", "redis://localhost:6379/15")
DB, MODEL, N = "rop_flow_test", "densenet121.ra_in1k", 10


class Queue:
    """Đóng vai SQS: giữ tin, giao cho container theo đúng dạng sự kiện của SQS."""
    def __init__(self):
        self.messages = []

    def send(self, messages):
        self.messages += messages

    def deliver(self, container, size=5):
        failed = []
        for i in range(0, len(self.messages), size):
            ev = {"Records": [{"messageId": f"{i + k}", "body": json.dumps(m), "attributes": {"ApproximateReceiveCount": "1"}}
                              for k, m in enumerate(self.messages[i:i + size])]}
            r = container(ev)
            failed += r.get("batchItemFailures", [r])
        return failed


class Folder:
    def url(self, key, seconds):
        return key


def gradcam(db, api, head, q, c, image, made):
    path, q.messages = f"/images/{image}/gradcam", []
    api.get(f"/images/{image}/prediction", headers=head)               # để bản cũ nằm trong cache
    r = api.post(path, headers=head)
    ok(r.status_code == 202 and [m["task"] for m in q.messages] == ["gradcam"], "nhận yêu cầu Grad-CAM")
    t = time.perf_counter()
    failed = q.deliver(c)
    t = time.perf_counter() - t
    j = db.jobs.find_one({"_id": r.json()["job_id"]})
    if failed or j["status"] != "succeeded":
        print(failed, j, c.logs())
    ok(not failed and j["status"] == "succeeded", f"Grad-CAM xong, lần đầu {t:.1f} s")
    got = api.get(path, headers=head).json()
    with open(os.path.join(made, got["url"].removeprefix("outputs/")), "rb") as f:
        data = f.read()
    ok(data[8:12] == b"WEBP" and not got["empty"], f"ảnh {len(data) / 1024:.0f} KB, tỉ phần {got['share']:.2f}")
    ok(api.get(f"/images/{image}/prediction", headers=head).json()["gradcam_key"] == got["url"], "dự đoán trong cache đã được thay")
    before = db.predictions.find_one({"image_id": image}), db.jobs.find_one({"_id": j["_id"]})
    ok(not q.deliver(c) and before == (db.predictions.find_one({"image_id": image}), db.jobs.find_one({"_id": j["_id"]})), "giao lại tin: không đổi gì")
    ok(api.post(path, headers=head).status_code == 200, "đã có thì không tính lại")


def main(lake):
    models, want, images = load_real(lake)
    model = next(m for m in models if m["id"].startswith(MODEL + ":"))
    with open(f"{lake}/models/{model['id'].replace(':', '/')}/_manifest.json", encoding="utf-8") as f:
        man = json.load(f)
    want, now = want[model["id"]], datetime.now(timezone.utc)
    ids = sample(images, set(want), N)
    cl = MongoClient(MONGO)
    cl.drop_database(DB)
    db = cl[DB]
    with open("seed/validators.json", encoding="utf-8") as f:
        v = json.load(f)
    try:
        for c in ("jobs", "predictions", "models"):
            db.create_collection(c, validator={"$jsonSchema": v[c]}, validationLevel="strict")
        db.predictions.create_index([("image_id", 1), ("model_version", 1)], unique=True)
        db.users.insert_one({"_id": "u", "org_id": "org_flow", "effective_mask": Int64(0x1FF7), "perm_version": 1, "status": "active"})
        db.models.insert_one({"_id": model["id"], **{k: man[k] for k in ("model_name", "model_version", "onnx_file", "onnx_sha256", "data_version")},
                              "metrics": {}, "status": "active", "uploaded_by": "a", "activated_by": "b", "simulated": False})
        with tempfile.TemporaryDirectory() as tmp:
            for i in ids:
                d = images[i]
                db.images.insert_one({"_id": i, "org_id": "org_flow", "case_id": d["case_id"], "status": d["status"], "qc": {"flags": []},
                                      "source": d["source"], "source_path": d["source_path"], "s3": {"bronze": f"s3://lake/{bronze(d, tmp)}"}})
            made = os.path.join(tmp, "made")
            os.mkdir(made)
            os.chmod(made, 0o777)                                  # container chạy bằng người dùng khác
            q = Queue()
            api = TestClient(create_app(MONGO, DB, REDIS, queue=q, storage=Folder()))
            head = {"Authorization": "Bearer " + auth.mint("u", 1)}
            env = {"MONGO_URI": "mongodb://mongo:27017/?directConnection=true", "MONGO_DB": DB, "REDIS_URL": "redis://redis:6379/15"}
            with Container([(tmp, "objects/bronze"), (f"{lake}/models", "models"), (made, "outputs")], env, os.environ.get("ROP_NETWORK", "rop_default")) as c:
                r = api.post("/predict", headers=head, json={"image_ids": ids})
                ok(r.status_code == 202 and len(q.messages) == N, f"nhận yêu cầu, {len(q.messages)} tin")
                job = f"/jobs/{r.json()['job_id']}"
                ok(api.get(job, headers=head).json()["status"] == "queued", "job đang chờ (đã vào cache)")
                failed = q.deliver(c)
                if failed:
                    print(failed, c.logs())
                j = api.get(job, headers=head).json()
                ok(not failed and (j["status"], j["progress"]) == ("succeeded", 1), "job xong, cache cũ đã bị xóa")
                before = list(db.predictions.find().sort("_id")), db.jobs.find_one()
                ok(not q.deliver(c) and before == (list(db.predictions.find().sort("_id")), db.jobs.find_one()), "giao lại toàn bộ tin: dự đoán và job không đổi")
                ok({x["image_id"]: x["error"] for x in db.jobs.find_one()["results"]} == dict.fromkeys(ids), "job vẫn đủ kết quả, không lỗi")
                gradcam(db, api, head, q, c, max(ids, key=want.get), made)
        got = {i: api.get(f"/images/{i}/prediction", headers=head).json() for i in ids}
        d = max(abs(got[i]["probs"]["ensemble"] - prob(want[i])) for i in ids)
        ok(d < TOL and len({p["probs"]["ensemble"] for p in got.values()}) > 1, f"{N} dự đoán đọc qua API, lệch xác suất tối đa {d:.1e}")
        p = got[ids[0]]
        m, img = db.models.find_one({"_id": p["model_version"]}), db.images.find_one({"_id": p["image_id"]})
        with open(f"{lake}/shards/{p['data_version']}/manifest.json", encoding="utf-8") as f:
            data = json.load(f)
        ok(m["onnx_sha256"] == p["onnx_sha256"] and data["checksum"] == man["data_checksum"], "truy ngược: dự đoán → mô hình → dữ liệu huấn luyện")
        print("     ", p["model_version"], "→", p["data_version"], data["checksum"][:12], "→ ảnh", img["source"], p["image_id"][:12])
    finally:
        cl.drop_database(DB)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
