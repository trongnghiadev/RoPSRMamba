"""Đưa phần dòng dõi nằm ở Iceberg về MongoDB để API trả được ngay (đề tài §6.6, O4). Chạy sau mỗi lần chạy pipeline, kể cả lần lỗi,
và sau j1_models.

- `gold.data_versions` → collection `data_versions` (`_id` là tag). Chỉ lấy phiên bản đã có tag trỏ đúng snapshot: dòng không có
  tag là của lần J8 chết giữa chừng. Phiên bản đã ghi thì không đổi; Iceberg khác MongoDB là lỗi.
- `ops.pipeline_runs` → collection `pipeline_runs`, `kind: "step"`, mỗi lần chạy một bước là một document. Lỗi chỉ mang theo loại lỗi:
  nội dung lỗi có thể chứa đường dẫn tệp gốc, tức mã bệnh nhân. Muốn xem đủ thì đọc bảng Iceberg.
- `ml.models.train_code_sha256` → document `models` cùng `onnx_sha256` chưa có trường này.
    spark-submit spark/jobs/lineage_write_back.py
"""
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

CATALOG = os.environ.get("ROP_CATALOG", "local")
FIELDS = ("manifest_snapshot", "checksum", "contract_run_id", "split_version", "preprocess_version", "external_source", "code_commit")
STEP = ("run_id", "step", "attempt", "engine", "status", "seconds", "cores", "vcpu_hours", "output_table", "output_rows", "output_snapshot", "code_commit")


def error_kind(status, error):
    """Loại lỗi, không kèm nội dung. Job tự dừng thì không có loại lỗi: `status` đã nói đủ."""
    if status != "failed" or not error:
        return None
    # `goi.Loai: nội dung` hoặc `Caused by: goi.Loai: …`; lấy dòng sau cùng, vì bản ghi chỉ giữ phần cuối của traceback
    found = re.findall(r"^(?:Caused by: |: )?([A-Za-z_][\w.$]*)(?::|$)", error, re.M)
    kinds = [x.rsplit(".", 1)[-1] for x in found if re.search(r"(Error|Exception|Interrupt|Exit)$", x)]
    return kinds[-1] if kinds else None


def step_documents(rows, now):
    """rows: dòng của ops.pipeline_runs (dict). Cùng run_id mà chạy tiếp từ một bước thì lần thử đếm lại từ 1, nên `_id` có cả giờ bắt đầu."""
    utc = lambda t: t.replace(tzinfo=timezone.utc)          # noqa: E731
    return [{"_id": f"{r['run_id']}/{r['step']}/{r['started_at']:%Y%m%dT%H%M%S.%f}", "kind": "step", **{k: r[k] for k in STEP},
             "error": error_kind(r["status"], r["error"]), "started_at": utc(r["started_at"]), "ended_at": utc(r["ended_at"]), "copied_at": now} for r in rows]


def write_steps(db, docs):
    """Thêm các lần chạy chưa có, trả số vừa thêm. Bản đã ghi thì giữ nguyên."""
    return sum(db.pipeline_runs.update_one({"_id": d["_id"]}, {"$setOnInsert": {k: v for k, v in d.items() if k != "_id"}}, upsert=True).upserted_id is not None for d in docs)


def documents(rows, tags):
    """rows: dòng của gold.data_versions (dict), tags: {tag: snapshot} → document cho các phiên bản đã có tag."""
    return [{"_id": r["data_version"], **{k: r[k] for k in FIELDS}, "counts": json.loads(r["counts"]),
             "created_at": r["created_at"].replace(tzinfo=timezone.utc)}
            for r in rows if tags.get(r["data_version"]) == r["manifest_snapshot"]]


def write_versions(db, docs):
    """Thêm phiên bản chưa có, trả số vừa thêm. Khác nội dung với bản đã ghi thì dừng, không ghi đè."""
    n = 0
    for d in docs:
        body = {k: v for k, v in d.items() if k != "_id"}
        r = db.data_versions.update_one({"_id": d["_id"]}, {"$setOnInsert": body}, upsert=True)
        n += r.upserted_id is not None
        old = db.data_versions.find_one({"_id": d["_id"]})
        bad = [k for k in (*FIELDS, "counts") if old.get(k) != d[k]]
        if bad:
            raise SystemExit(f"{d['_id']}: MongoDB khác Iceberg ở {', '.join(bad)}")
    return n


def write_train_code(db, rows):
    """rows: (tên, phiên bản, onnx_sha256, train_code_sha256). Trả (số vừa bổ sung, các mô hình thiếu hoặc khác Iceberg)."""
    n = sum(db.models.update_one({"_id": f"{name}:{version}", "onnx_sha256": sha, "train_code_sha256": {"$exists": False}},
                                    {"$set": {"train_code_sha256": code}}).modified_count for name, version, sha, code in rows)
    bad = [f"{name}:{version}" for name, version, sha, code in rows
           if not db.models.find_one({"_id": f"{name}:{version}", "onnx_sha256": sha, "train_code_sha256": code}, {"_id": 1})]
    return n, bad


def main():
    from pymongo import MongoClient
    from pyspark.sql import SparkSession

    from spark.common import mongo
    spark = SparkSession.builder.appName("lineage-write-back").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    client = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))
    runs = f"{CATALOG}.ops.pipeline_runs"
    if spark.catalog.tableExists(runs):          # ghi trước: lần chạy lỗi có thể chưa tạo ra các bảng bên dưới
        steps = step_documents([r.asDict() for r in spark.table(runs).collect()], datetime.now(timezone.utc))
        print(f"pipeline_runs: {len(steps)} lượt chạy bước, thêm {write_steps(client[mongo.DB], steps)}")
    rows = [r.asDict() for r in spark.table(f"{CATALOG}.gold.data_versions").collect()]
    tags = {r["name"]: r["snapshot_id"] for r in
            spark.sql(f"SELECT name, snapshot_id FROM {CATALOG}.gold.manifest.refs WHERE type = 'TAG'").collect()}
    models = [tuple(r) for r in spark.table(f"{CATALOG}.ml.models").select("model_name", "model_version", "onnx_sha256",
                                                                          "train_code_sha256").collect()]
    spark.stop()
    docs = documents(rows, tags)
    with client as cl:
        db = cl[mongo.DB]
        print(f"data_versions: {len(docs)}/{len(rows)} phiên bản có tag, thêm {write_versions(db, docs)}")
        n, bad = write_train_code(db, models)
        print(f"models: bổ sung {n}")
    if bad:
        sys.exit(f"models: MongoDB thiếu hoặc khác Iceberg: {', '.join(bad)}")


if __name__ == "__main__":
    main()
