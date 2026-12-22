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
    assert not ok and all(u[f] is None for f in M["fields"]) and u["mapping_version"] == "lm-0.1"


def test_plus_from_and_null_not_guessed():
    u, _ = unify(M, "ostrava", "DG4", "PF2")
    assert (u["rop_binary"], u["rop_stage"], u["plus_status"], u["other_pathology"]) == (1, 3, "plus", None)
    u, _ = unify(M, "farfum", "3")
    assert u["plus_status"] == "plus" and u["rop_binary"] is None      # FARFUM không có nhãn ROP có/không
    u, _ = unify(M, "shenzhen", "laser scars")
    assert u["treated"] is True and u["rop_binary"] is None


def test_unknown_field_rejected(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text("mapping_version: x\nfields: [rop_binary]\nsources:\n  a:\n    labels:\n      n: {rop_bin: 0}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load(str(p))


def _raw_rows():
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
