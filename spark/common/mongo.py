"""Đọc/ghi MongoDB từ PySpark (đề tài §6.11).

URI lấy từ biến môi trường MONGO_URI, không ghi trong mã. Trên AWS URI không có mật khẩu:
authMechanism=MONGODB-AWS, driver dùng credentials tạm của IAM role đang chạy job. Trên Glue, URI
đến qua tham số job --MONGO_URI; script đặt vào os.environ trước khi gọi session().
"""
import json
import os

from pyspark.sql import SparkSession
from pyspark.sql import types as T

DB = "rop_ops"


def session(app="rop-mongo"):
    uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")
    return (SparkSession.builder.appName(app)
            .config("spark.mongodb.read.connection.uri", uri)
            .config("spark.mongodb.write.connection.uri", uri)
            .getOrCreate())


def read(spark, coll, pipeline=None, schema=None, db=DB):
    """Đọc một collection; `pipeline` được đẩy xuống MongoDB ($match/$project chạy phía máy chủ)."""
    r = spark.read.format("mongodb").option("database", db).option("collection", coll)
    if pipeline:
        r = r.option("aggregation.pipeline", json.dumps(pipeline))
    if schema is not None:
        r = r.schema(schema)
    return r.load()


def update(df, coll, batch=500):
    """Ghi ngược: $set các cột của df vào document có cùng _id (không tạo document mới)."""
    (df.write.format("mongodb").mode("append")
       .option("database", DB).option("collection", coll)
       .option("operationType", "update").option("idFieldList", "_id")
       .option("upsertDocument", "false").option("maxBatchSize", batch)
       .save())


S, I, L, D, B, TS = T.StringType(), T.IntegerType(), T.LongType(), T.DoubleType(), T.BooleanType(), T.TimestampType()


def _f(name, t):
    return T.StructField(name, t, True)


UNIFIED = T.StructType([_f("rop_binary", I), _f("rop_stage", I), _f("aggressive_rop", B), _f("plus_status", S),
                        _f("treated", B), _f("other_pathology", S), _f("mapping_version", S)])

# labels.raw khác nhau theo nguồn → đọc thành chuỗi JSON thay vì để connector tự suy schema.
IMAGES = T.StructType([
    _f("_id", S), _f("source", S), _f("org_id", S), _f("case_id", S), _f("patient_key", S), _f("eye", S),
    _f("device", S), _f("width", I), _f("height", I), _f("bytes", L), _f("format", S),
    _f("labels", T.StructType([_f("raw", S), _f("unified", UNIFIED)])),
    _f("qc", T.StructType([_f("brightness", D), _f("blur_lapvar", D), _f("flags", T.ArrayType(S))])),
    _f("dup_group", S),
    _f("also_seen_at", T.ArrayType(T.StructType([_f("source", S), _f("source_path", S), _f("case_id", S),
                                                 _f("labels_raw", S)]))),
    _f("status", S), _f("exclude_reason", S), _f("updated_at", TS),
])

CASES = T.StructType([
    _f("_id", S), _f("org_id", S), _f("case_code", S), _f("source", S), _f("patient_key", S), _f("sex", S),
    _f("ga_weeks", D), _f("birth_weight_g", D), _f("pma_weeks", D), _f("exam_date", TS), _f("device", S),
    _f("n_images", I), _f("has_rop", B), _f("max_stage", I), _f("created_by", S), _f("updated_at", TS),
])

PREDICTIONS = T.StructType([
    _f("_id", S), _f("image_id", S), _f("job_id", S), _f("case_id", S), _f("org_id", S), _f("model_version", S),
    _f("probs", T.StructType([_f("ensemble", D)])), _f("pred", S), _f("confidence", D), _f("drift_score", D),
    _f("ood_flag", B), _f("created_at", TS),
])

USERS = T.StructType([
    _f("_id", S), _f("org_id", S), _f("roles", T.ArrayType(S)), _f("grant_mask", L), _f("deny_mask", L),
    _f("effective_mask", L), _f("status", S),
])

ROLES = T.StructType([_f("_id", S), _f("mask", L)])

JOBS = T.StructType([
    _f("_id", S), _f("type", S), _f("org_id", S), _f("user_id", S), _f("case_id", S), _f("status", S),
    _f("attempts", I), _f("created_at", TS), _f("finished_at", TS),
])

AUDIT = T.StructType([_f("_id", S), _f("org_id", S), _f("actor_id", S), _f("action", S), _f("target", S), _f("at", TS)])
