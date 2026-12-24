"""J2: bảng ánh xạ nhãn, và kết quả trên tệp gốc khớp nhãn thống nhất của seed từng ảnh."""
import collections
import json
import os

import pytest

from spark.labels.mapping import load, unify

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
M = load()


def test_unmapped_gives_all_null():
    u, ok = unify(M, "ostrava", "DG13", "PF2")
    assert not ok and all(u[f] is None for f in M["fields"]) and u["mapping_version"] == "lm-0.2"


def test_plus_from_and_null_not_guessed():
    u, _ = unify(M, "ostrava", "DG4", "PF2")
    assert (u["rop_binary"], u["rop_stage"], u["plus_status"], u["other_pathology"]) == (1, 3, "plus", None)
    u, _ = unify(M, "farfum", "3")
    assert u["plus_status"] == "plus" and u["rop_binary"] is None      # FARFUM không có nhãn ROP có/không
    u, _ = unify(M, "shenzhen", "laser scars")
    assert u["treated"] is True and u["rop_binary"] is None


def test_status_post_rop_is_mapped_but_treatment_unknown():
    u, ok = unify(M, "ostrava", "DG9", "PF2")
    assert ok and u.pop("mapping_version") == "lm-0.2"
    assert {k: v for k, v in u.items() if v is not None} == {"plus_status": "plus"}


def test_unknown_field_rejected(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text("mapping_version: x\nfields: [rop_binary]\nsources:\n  a:\n    labels:\n      n: {rop_bin: 0}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load(str(p))


def _raw_rows():
    pytest.importorskip("pandas")
    os.environ.setdefault("RAW_DIR", os.path.join(ROOT, "data", "raw"))
    from spark.jobs import bronze_local as b
    b.RAW = os.environ["RAW_DIR"]
    return [r for g in (b.ostrava, b.shenzhen, b.farfum, b.hvdropdb, b.rop_vl) for r in g() if not r["is_mask"]]


@pytest.mark.skipif(not (os.path.isdir(os.path.join(ROOT, "data", "raw")) and
                         os.path.isfile(os.path.join(ROOT, "seed", "rop_ops", "images.ndjson"))),
                    reason="cần data/raw và seed đã dựng")
def test_matches_seed_per_image():
    def key(source, path, sha):
        # Ostrava trong bronze là bản có chữ in đè (R08 mới đổi sang bản không chữ), khác sha256 với seed:
        # so theo tên tệp, vốn giống nhau ở hai bản. Nguồn khác so theo sha256.
        return ("ostrava", os.path.basename(path)) if source == "ostrava" else (source, sha)

    seed, also = {}, set()
    with open(os.path.join(ROOT, "seed", "rop_ops", "images.ndjson"), encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            seed[key(d["source"], d["source_path"], d["_id"])] = d["labels"]["unified"]   # nhãn của bản đại diện
            also.update(key(d["source"], a["source_path"], d["_id"]) for a in d.get("also_seen_at", [])
                        if a["source"] == d["source"])
    got = collections.defaultdict(set)
    for r in _raw_rows():
        u, _ = unify(M, r["source"], r["label_raw"], r["plus_raw"])
        got[key(r["source"], r["source_path"], r["sha256"])].add(json.dumps(u, sort_keys=True))
    assert set(got) == set(seed) | also, (len(set(got) - set(seed) - also), len(set(seed) - set(got)))
    # chỉ so ở đường dẫn đại diện; bản trùng (also_seen_at) có thể mang nhãn khác, R01 xử lý
    single = {k: next(iter(v)) for k, v in got.items() if len(v) == 1 and k in seed}
    diff = [(k, v, seed[k]) for k, v in single.items() if json.loads(v) != seed[k]]
    assert not diff, (len(diff), diff[:3])
    multi = collections.Counter(k[0] for k, v in got.items() if k in seed and len(v) > 1)
    # HVDROPDB: cùng ảnh ở phần phân loại (có nhãn) và phần phân đoạn (không nhãn); Shenzhen, ROP-VL: ca R01
    assert multi == {"hvdropdb": 97, "shenzhen": 3, "rop_vl": 1}, multi
    assert len(single) == 10_857
    print("so được", len(single), "ảnh")


def test_unknown_plus_is_unmapped():
    _, ok = unify(M, "ostrava", "DG4", "PF1")
    assert not ok
    with pytest.raises(KeyError):
        unify(M, "macretina", "x")


@pytest.fixture(scope="module")
def spark():
    SparkSession = pytest.importorskip("pyspark.sql").SparkSession     # CI không có Spark: chỉ chạy phần thuần Python
    s = SparkSession.builder.appName("test-j2").getOrCreate()
    s.sparkContext.setLogLevel("ERROR")
    yield s
    s.stop()                                   # để test sau tự tạo session với cấu hình của mình


def test_job_join_and_contract(spark):
    from spark.jobs.j2_labels import build
    cols = "source string, source_path string, sha256 string, label_raw string, plus_raw string, is_mask boolean"
    raw = spark.createDataFrame([("ostrava", "a.jpg", "s1", "DG4", "PF2", False),
                                 ("ostrava", "b.jpg", "s2", "DG13", "PF0", False),
                                 ("hvdropdb", "seg/1.png", "s3", None, None, False),
                                 ("hvdropdb", "seg_masks/1.png", "s4", None, None, True),
                                 ("farfum", "p1/x.jpg", "s5", "2", None, False)], cols)
    out = {r.source_path: r for r in build(spark, raw, M).collect()}
    assert set(out) == {"a.jpg", "b.jpg", "seg/1.png", "p1/x.jpg"}          # mask bị loại, không nhân dòng
    assert (out["a.jpg"].rop_stage, out["a.jpg"].plus_status, out["a.jpg"].unmapped_label) == (3, "plus", False)
    assert out["b.jpg"].unmapped_label and out["b.jpg"].plus_status is None
    assert out["seg/1.png"].unmapped_label and out["p1/x.jpg"].plus_status == "pre-plus"
    bad = spark.createDataFrame([("shenzhen", "x.jpg", "s6", "Stage9", None, False)], cols)
    with pytest.raises(SystemExit):
        build(spark, bad, M)


def test_label_map_table_written_once(spark):
    from spark.jobs.j2_labels import full_table, save_map
    rows = full_table(spark, M).collect()
    n = sum(len(s["labels"]) * len(s.get("plus_from", [None])) for s in M["sources"].values())
    assert len(rows) == n and {r.mapping_version for r in rows} == {"lm-0.2"}
    spark.sql("CREATE NAMESPACE IF NOT EXISTS local.test_j2")
    spark.sql("DROP TABLE IF EXISTS local.test_j2.label_map")
    assert save_map(spark, M, "local.test_j2.label_map")
    assert not save_map(spark, M, "local.test_j2.label_map")              # chạy lại cùng phiên bản: không ghi thêm
    try:
        assert spark.table("local.test_j2.label_map").count() == n
        import copy
        m2 = copy.deepcopy(M)
        m2["sources"]["farfum"]["labels"]["3"]["plus_status"] = "pre-plus"   # sửa nội dung, quên tăng phiên bản
        with pytest.raises(SystemExit):
            save_map(spark, m2, "local.test_j2.label_map")
    finally:
        spark.sql("DROP TABLE IF EXISTS local.test_j2.label_map")
        spark.sql("DROP NAMESPACE IF EXISTS local.test_j2")


def test_past_rop_comes_from_the_raw_label(spark):
    from spark.jobs.export_stats import visit_labels
    t = "case_id string, status string, labels struct<raw:string,unified:struct<rop_binary:int>>"
    img = spark.createDataFrame([("a", "ingested", ('{"DG": 9, "PF": 0}', (None,))), ("a", "ingested", ('{"DG": 0}', (0,))),
                                 ("b", "ingested", ('{"DG": 3}', (1,))), ("c", "excluded", ('{"DG": 9}', (None,)))], t)
    assert {r._id: (r.rop, r.past_rop) for r in visit_labels(img).collect()} == {"a": (0, True), "b": (1, False)}
