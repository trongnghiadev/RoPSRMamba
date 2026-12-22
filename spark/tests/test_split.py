"""J6: gán split theo nhóm (spark/split/assign.py) và kiểm tra trên gold.manifest nếu đã chạy J6."""
import random

import pytest

from spark.split.assign import FRACTIONS, assign


def groups(n=400, seed=0):
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        src = rnd.choice(["ostrava", "rop_vl", "hvdropdb", "shenzhen"])
        out.append({"group_id": f"g{i:04d}", "source": src, "n": rnd.choice([1, 1, 2, 5, 30]), "pos": rnd.random() < 0.3,
                    "has_external": src == "shenzhen"})
    return out


def test_deterministic_and_order_independent():
    g = groups()
    a = assign(g, "shenzhen", 7)
    b = assign(list(reversed(g)), "shenzhen", 7)
    assert a == b
    assert assign(g, "shenzhen", 8) != a                      # seed khác → phân chia khác


def test_external_and_fractions():
    g = groups(2000)
    a = assign(g, "shenzhen", 1)
    for x in g:
        assert (a[x["group_id"]] == "test_external") == x["has_external"]
    internal = [x for x in g if not x["has_external"]]
    total = sum(x["n"] for x in internal)
    for s, f in FRACTIONS.items():
        got = sum(x["n"] for x in internal if a[x["group_id"]] == s) / total
        assert abs(got - f) < 0.03, (s, got)
    for src in ("ostrava", "rop_vl"):                         # mỗi tầng nguồn × nhãn đều có mặt ở cả ba split
        for pos in (True, False):
            assert {a[x["group_id"]] for x in internal if x["source"] == src and x["pos"] == pos} == set(FRACTIONS)


def test_guards():
    with pytest.raises(SystemExit):
        assign(groups(), "hvdropdb", 1)
    with pytest.raises(SystemExit):
        assign(groups(), "shenzhen", 1, {"train": 0.8, "val": 0.1, "test": 0.2})
    assert assign([{"group_id": "x", "source": "ostrava", "n": 0, "pos": False, "has_external": False}], "shenzhen", 1) == {}


def test_manifest_no_leak():
    """Trên gold.manifest thật (cần đã chạy J6): mỗi nhóm, bệnh nhân, dup_group J4 nằm trong đúng một split."""
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession, functions as F
    spark = SparkSession.builder.getOrCreate()
    if not spark.catalog.tableExists("local.gold.manifest"):
        pytest.skip("chưa chạy J6")
    m = spark.table("local.gold.manifest")
    for col in ("split_group", "patient_key"):
        assert m.where(F.col(col).isNotNull()).groupBy(col).agg(F.countDistinct("split").alias("k")).where("k > 1").count() == 0
    d = m.join(spark.table("local.silver.image_dedup").select(F.col("_id").alias("image_id"), "dup_group"), "image_id")
    assert d.where("dup_group IS NOT NULL").groupBy("dup_group").agg(F.countDistinct("split").alias("k")).where("k > 1").count() == 0
    assert m.where("rop_binary IS NULL OR silver_uri IS NULL").count() == 0
    ext = m.where("split = 'test_external'").select("source").distinct().collect()
    assert [r.source for r in ext] == [m.first().external_source]
    ex = spark.table("local.gold.split_excluded")
    assert m.count() + ex.count() == spark.table("local.bronze.images").count()
