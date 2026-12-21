"""Đọc MongoDB qua Spark phải ra đúng số document và đúng kiểu (chạy trong container spark).

    docker compose -f docker/compose.yaml exec spark python -m pytest spark/tests -q
"""
import json
import os

import pytest
from pymongo import MongoClient

from spark.common import mongo

URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")


@pytest.fixture(scope="module")
def spark():
    s = mongo.session("test-mongo-read")
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()


@pytest.fixture(scope="module")
def db():
    return MongoClient(URI)[mongo.DB]


@pytest.mark.parametrize("coll,schema", [("images", mongo.IMAGES), ("cases", mongo.CASES),
                                         ("predictions", mongo.PREDICTIONS)])
def test_count_matches_mongo(spark, db, coll, schema):
    assert mongo.read(spark, coll, None, schema).count() == db[coll].count_documents({})


def test_pushdown_match(spark, db):
    df = mongo.read(spark, "images", [{"$match": {"status": "excluded"}}], mongo.IMAGES)
    assert df.count() == db.images.count_documents({"status": "excluded"})


def test_labels_raw_is_json_string(spark):
    row = mongo.read(spark, "images", [{"$match": {"source": "ostrava"}}, {"$limit": 1}], mongo.IMAGES).first()
    raw = json.loads(row["labels"]["raw"])
    assert "DG" in raw


def test_masks_are_long(spark, db):
    from pyspark.sql import functions as F
    users = mongo.read(spark, "users", None, mongo.USERS)
    got = {r["_id"]: r["effective_mask"] for r in users.select("_id", "effective_mask").collect()}
    want = {u["_id"]: int(u["effective_mask"]) for u in db.users.find({}, {"effective_mask": 1})}
    assert got == want
    assert users.where(F.col("effective_mask").isNull()).count() == 0
