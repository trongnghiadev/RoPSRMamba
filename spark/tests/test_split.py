"""J6: gán split theo nhóm (spark/split/assign.py) và kiểm tra trên gold.manifest nếu đã chạy J6."""
import random

import pytest

from spark.split.assign import FRACTIONS, assign


def groups(n=400, seed=0):
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        src = rnd.choice(["ostrava", "rop_vl", "hvdropdb", "shenzhen"])
        n = rnd.choice([1, 1, 2, 5, 30])
        out.append({"group_id": f"g{i:04d}", "source": src, "n": n, "p": n if rnd.random() < 0.3 else 0,
                    "has_external": src == "shenzhen"})
    return out


def test_deterministic_and_order_independent():
    g = groups()
    a = assign(g, "shenzhen", 7)
    b = assign(list(reversed(g)), "shenzhen", 7)
    assert a == b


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
    for src in ("ostrava", "rop_vl"):                         # mỗi nguồn có ảnh dương và âm ở cả ba split
        for pos in (True, False):
            assert {a[x["group_id"]] for x in internal if x["source"] == src and (x["p"] > 0) == pos} == set(FRACTIONS)


@pytest.mark.parametrize("seed", range(6))
def test_positive_balance_with_skewed_groups(seed):
    """Như Ostrava: vài nhóm rất lớn gần toàn dương tính + nhiều nhóm nhỏ. Tỉ lệ dương mỗi split lệch ≤ 0,06."""
    rnd = random.Random(seed)
    g = [{"group_id": f"big{i}", "source": "ostrava", "n": n, "p": int(n * q), "has_external": False}
         for i, (n, q) in enumerate([(576, 0.97), (136, 0.6), (119, 0.0), (109, 0.8)])]
    for i in range(180):
        n = rnd.randint(5, 40)
        g.append({"group_id": f"s{i}", "source": "ostrava", "n": n, "p": rnd.choice([0, 0, 0, n // 3, n]), "has_external": False})
    a = assign(g, "shenzhen", seed)
    rate = {s: sum(x["p"] for x in g if a[x["group_id"]] == s) / sum(x["n"] for x in g if a[x["group_id"]] == s)
            for s in FRACTIONS}
    overall = sum(x["p"] for x in g) / sum(x["n"] for x in g)
    assert all(abs(r - overall) <= 0.06 for r in rate.values()), rate


def test_guards():
    with pytest.raises(SystemExit):
        assign(groups(), "hvdropdb", 1)
    with pytest.raises(SystemExit):
        assign(groups(), "shenzhen", 1, {"train": 0.8, "val": 0.1, "test": 0.2})
    assert assign([{"group_id": "x", "source": "ostrava", "n": 0, "p": 0, "has_external": False}], "shenzhen", 1) == {}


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
    # mọi group_key (bệnh nhân, cặp sinh đôi, một tệp có ở hai bệnh nhân) nằm trong đúng một split, kể cả qua sha256
    keys = spark.table("local.silver.images_repaired").where("NOT is_mask").select(F.col("sha256").alias("image_id"), "group_key")
    assert m.join(keys.distinct(), "image_id").groupBy("group_key").agg(F.countDistinct("split").alias("k")).where("k > 1").count() == 0
    ext_groups = m.where("split = 'test_external'").select("split_group").distinct()
    assert m.where("split <> 'test_external'").join(ext_groups, "split_group").count() == 0
    ext = m.where("split = 'test_external'").select("source").distinct().collect()
    assert [r.source for r in ext] == [m.first().external_source]
    ex = spark.table("local.gold.split_excluded")
    assert m.count() + ex.count() == spark.table("local.bronze.images").count()
