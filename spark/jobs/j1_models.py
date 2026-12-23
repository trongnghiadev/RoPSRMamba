"""J1 (phần mô hình): đăng ký mô hình từ `landing/_colab/kind=model/` (đề tài §6.7). Colab không ghi thẳng vào `models/`.

Mỗi thư mục `dv=…/model=…/version=…/` (colab/export_onnx.py ghi) chỉ được nhận khi `_manifest.json` đủ (`complete`), tên thư mục
khớp manifest, mọi tệp đúng SHA256 và tệp phục vụ nằm trong danh sách. Sau đó:
- chép sang `models/<tên>/<phiên bản>/`; phiên bản đã có thì không bao giờ bị ghi đè, khác nội dung là lỗi;
- thêm dòng vào `<catalog>.ml.models` và document `models` (`candidate`) trên MongoDB nếu chưa có. Trạng thái và người kích hoạt
  của document đã có không bị đụng tới: chuyển `active` là việc của API.
Gói lỗi chỉ bị bỏ qua, các gói khác vẫn được đăng ký; có gói lỗi thì mã thoát khác 0.
    UPLOADED_BY=<user_id> spark-submit spark/jobs/j1_models.py
"""
import glob
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

CATALOG = os.environ.get("ROP_CATALOG", "local")
LAKE = os.environ.get("LAKE_DIR", "work/lake")
TABLE = os.environ.get("MODELS_TABLE", f"{CATALOG}.ml.models")
SCHEMA = ("model_name string, model_version string, data_version string, preprocess_version string, onnx_file string, onnx_sha256 string, "
          "params string, metrics string, files string, train_code_sha256 string, status string, uploaded_by string, registered_at timestamp")
KEYS = ("data_version", "preprocess_version", "onnx_file", "onnx_sha256", "train_code_sha256")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")     # tên dùng làm đường dẫn: không có "/", không bắt đầu bằng "."


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check(run_dir):
    """→ (manifest, None) nếu hợp lệ, hoặc (None, lý do)."""
    path = os.path.join(run_dir, "_manifest.json")
    if not os.path.exists(path):
        return None, "thiếu _manifest.json"
    try:
        m = read_json(path)
    except ValueError:
        return None, "_manifest.json hỏng"
    if m.get("kind") != "model" or m.get("complete") is not True:
        return None, f"kind={m.get('kind')}, complete={m.get('complete')}"
    lack = [k for k in KEYS if not isinstance(m.get(k), str)]
    if lack:
        return None, f"manifest thiếu {', '.join(lack)}"
    files = m.get("files") or {}
    for v in (m.get("model_name"), m.get("model_version"), *files):
        if not NAME.fullmatch(str(v)):
            return None, f"tên không hợp lệ: {v}"
    want = [f"dv={m.get('data_version')}", f"model={m['model_name']}", f"version={m['model_version']}"]
    if os.path.normpath(run_dir).split(os.sep)[-3:] != want:
        return None, "tên thư mục không khớp manifest"
    if not {"metrics.json", "model_card.md"} <= set(files) or files.get(m.get("onnx_file")) != m.get("onnx_sha256"):
        return None, "thiếu metrics.json, model_card.md, hoặc onnx_sha256 không phải của tệp phục vụ"
    for name, sha in files.items():
        p = os.path.join(run_dir, name)
        if not os.path.exists(p) or sha256_file(p) != sha:
            return None, f"{name}: thiếu hoặc SHA256 khác manifest"
    try:
        metrics = read_json(os.path.join(run_dir, "metrics.json"))
        summary(metrics), metrics["config"]
    except (ValueError, KeyError, TypeError) as err:
        return None, f"metrics.json hỏng hoặc thiếu {err}"
    return m, None


def publish(run_dir, m, lake=LAKE):
    """Chép sang models/. Trả True nếu là phiên bản mới; phiên bản cũ khác nội dung thì báo lỗi."""
    dst = os.path.join(lake, "models", m["model_name"], m["model_version"])
    if os.path.exists(dst):
        old = read_json(os.path.join(dst, "_manifest.json"))
        if old["files"] != m["files"] or any(sha256_file(os.path.join(dst, n)) != s for n, s in m["files"].items()):
            raise ValueError(f"{dst} đã có và khác nội dung; đổi nội dung thì phải là phiên bản mới")
        return False
    tmp = dst + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for n in (*m["files"], "_manifest.json"):
        shutil.copyfile(os.path.join(run_dir, n), os.path.join(tmp, n))
    os.rename(tmp, dst)                                  # có thư mục đích là đã chép đủ
    return True


def summary(metrics):
    v = metrics["val"][metrics["served"]]
    return {"auc_val": v["auc"], "auc_val_ci95": v["auc_ci95"], "n_val": metrics["n"], "served": metrics["served"]}


def register(db, m, metrics, user, now):
    """Tạo document candidate nếu chưa có. Trả True nếu vừa tạo."""
    key = f"{m['model_name']}:{m['model_version']}"
    doc = {"model_name": m["model_name"], "model_version": m["model_version"], "onnx_file": m["onnx_file"], "onnx_sha256": m["onnx_sha256"],
           "data_version": m["data_version"], "preprocess_version": m["preprocess_version"], "metrics": summary(metrics),
           "status": "candidate", "uploaded_by": user, "activated_by": None, "simulated": False, "created_at": now, "updated_at": now}
    r = db.models.update_one({"_id": key}, {"$setOnInsert": doc}, upsert=True)
    if r.upserted_id is None and db.models.find_one({"_id": key})["onnx_sha256"] != m["onnx_sha256"]:
        raise ValueError(f"{key}: MongoDB đang giữ onnx_sha256 khác")
    return r.upserted_id is not None


def table_row(m, metrics, user, now):
    return (m["model_name"], m["model_version"], m["data_version"], m["preprocess_version"], m["onnx_file"], m["onnx_sha256"],
            json.dumps(metrics["config"], sort_keys=True), json.dumps(metrics, sort_keys=True, ensure_ascii=False),
            json.dumps(m["files"], sort_keys=True), m["train_code_sha256"], "candidate", user, now.replace(tzinfo=None))


def process(dirs, db, user, now, lake=LAKE, log=print):
    """Đăng ký từng gói. Trả (dòng cho ml.models, số gói lỗi)."""
    if db.users.find_one({"_id": user, "status": "active"}, {"_id": 1}) is None:
        raise SystemExit(f"UPLOADED_BY={user}: không có người dùng này hoặc đã khóa")
    rows, bad = [], 0
    for d in dirs:
        m, why = check(d)
        if m is not None:
            metrics = read_json(os.path.join(d, "metrics.json"))
            try:
                new_files, new_doc = publish(d, m, lake), register(db, m, metrics, user, now)
            except ValueError as err:
                m, why = None, err
        if m is None:
            bad += 1
            log(f"BỎ QUA {d}: {why}")
            continue
        rows.append(table_row(m, metrics, user, now))
        log(f"{m['model_name']}:{m['model_version']}: chép {'mới' if new_files else 'đã có'}, MongoDB {'mới' if new_doc else 'đã có'}")
    return rows, bad


def merge(spark, rows, table=TABLE):
    """Thêm các phiên bản chưa có. Trạng thái ở đây là lúc đăng ký; trạng thái hiện tại nằm ở MongoDB."""
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {table.rsplit('.', 1)[0]}")
    spark.sql(f"CREATE TABLE IF NOT EXISTS {table} ({SCHEMA}) USING iceberg")
    spark.createDataFrame(rows, SCHEMA).createOrReplaceTempView("j1_models")
    before = spark.table(table).count()
    spark.sql(f"""MERGE INTO {table} t USING j1_models s ON t.model_name = s.model_name AND t.model_version = s.model_version
                  WHEN NOT MATCHED THEN INSERT *""")
    return spark.table(table).count() - before


def main():
    from pymongo import MongoClient
    from pyspark.sql import SparkSession

    from spark.common import mongo
    user = os.environ.get("UPLOADED_BY") or sys.exit("cần UPLOADED_BY=<user_id>")
    dirs = sorted(glob.glob(os.path.join(LAKE, "landing", "_colab", "kind=model", "dv=*", "model=*", "version=*")))
    with MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")) as cl:
        rows, bad = process(dirs, cl[mongo.DB], user, datetime.now(timezone.utc))
    if rows:
        spark = SparkSession.builder.appName("j1-models").getOrCreate()
        spark.sparkContext.setLogLevel("ERROR")
        print(f"{TABLE}: thêm {merge(spark, rows)} dòng")
        spark.table(TABLE).select("model_name", "model_version", "data_version", "onnx_file", "status").show(truncate=False)
        spark.stop()
    if bad:
        sys.exit(f"{bad} gói lỗi")


if __name__ == "__main__":
    main()
