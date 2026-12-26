"""Bảng kết quả không được bịa số: thiếu thì nói thiếu, tệp đổi cấu trúc thì dừng."""
import csv
import json

import pytest

from experiments import results_table as t


def put(root, path, data):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    if path.endswith(".json"):
        p.write_text(json.dumps(data), encoding="utf-8")
    else:
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, list(data[0]))
            w.writeheader()
            w.writerows(data)


def rows(root, exp):
    return {what: d for what, d in t.PARTS[exp](t.Reader(str(root)))}


def test_nothing_measured_gives_no_number(tmp_path):
    got, missing = t.collect(str(tmp_path))
    assert got == [] and set(missing) == set(t.PARTS)
    text = t.markdown(got, missing)
    assert text.count("Chưa có số đo") == len(t.PARTS) and "| 0 " not in text


@pytest.mark.parametrize("x, want", [(0, "0"), (1, "1"), (10958, "10.958"), (0.0375, "0,038"), (0.99966, "0,9997"), (0.9999999, "0,9999999"), (-0.9999, "-0,9999"), (1e-9, "0,000000001"), (0.0004, "0,0004"), (1.035, "1,04"),
                                     (14.82, "14,8"), (1030.97, "1.031"), (99.96, "100,0"), (-0.0353, "-0,035"), ("", "không tính được")])
def test_numbers(x, want):
    assert t.number(x) == want


def test_nan_is_not_a_result():
    for x in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            t.number(x)


def e1_file(speeds, small=()):
    runs = [{"images": n, "images_per_min": v, "latency_s": {"p50": 1, "p95": 2}, "failed_messages": 0, "crashed": 1} for n, v in [*((1500, v) for v in speeds), *small]]
    return {"min_images": 1000, "images_per_min": {"runs": len(speeds)}, "runs": runs}


def test_ingest_uses_the_file_with_most_runs_and_only_full_batches(tmp_path):
    put(tmp_path, "work/e1/1.json", e1_file([800, 900, 1000], [(20, 5)]))
    put(tmp_path, "work/e1/2.json", e1_file([1]))
    got = rows(tmp_path, "E1")
    speed = got["thông lượng nạp ảnh"]
    assert (speed["value"], speed["low"], speed["high"], speed["runs"]) == (900, 800, 1000, 3) and t.few(speed)
    assert speed["sample"] == "1.500 ảnh mỗi đợt"
    assert got["tin lỗi"]["value"] == 4 and got["tin lỗi"]["sample"] == "4.520 ảnh"


def load(n, speed):
    return {"summary": {f"{n} ảnh": {"n": n, "images_per_min": speed, "usd_per_1000": 1, "p50_ms": 1, "p95_ms": 2}}, "rows": [{"ms": 1, "init_ms": 1}] * 5}


def test_a_later_small_trial_does_not_replace_the_main_run(tmp_path):
    for part in ("cold", "warm"):
        put(tmp_path, f"work/e7/{part}-20260101T000000.json", load(100, 1))
    put(tmp_path, "work/e7/load-20260101T000000.json", load(1000, 230))
    put(tmp_path, "work/e7/load-20260102T000000.json", load(1000, 240))
    put(tmp_path, "work/e7/load-20260103T000000.json", load(100, 10))
    assert rows(tmp_path, "E7")["thông lượng, 3 lời gọi cùng lúc"]["value"] == 240


DELAY = {"cửa sổ": "100", "đặc trưng": "đủ ba đặc trưng", "phát hiện trong 1.000 ảnh": "0.4", "độ trễ trung vị": "inf"}
FALSE_ALARM = {"cửa sổ": "100", "riêng, 0,2": "1.000 (0.990–1.000)", "riêng, hiệu chỉnh": "0.036 (0.012–0.072)"}
SOURCES = ("Ostrava RetCam 3", "Ostrava Phoenix ICON", "Ostrava cả ba máy", "ROP-VL")


def drift_files(root, window="100"):
    what = ("đổi sang Phoenix ICON", "đổi sang Forus Neo", "tối 50 %", "tối 20 %", "mờ sigma 2", "mờ sigma 0,5")
    put(root, "work/e14/delay.csv", [{**DELAY, "sự cố": w} for w in what])
    put(root, "work/e14/false_alarm.csv", [{**FALSE_ALARM, "nguồn": s, "cửa sổ": window} for s in SOURCES])


def test_drift_rows_say_when_it_was_missed_and_leave_out_rop_vl(tmp_path):
    drift_files(tmp_path)
    got = rows(tmp_path, "E14")
    assert got["tỉ lệ lần báo được trong 1.000 ảnh, mờ sigma 0,5"]["value"] == 0.4 and not any("trung vị" in k for k in got)
    assert not any("ROP-VL" in k for k in got) and "ROP-VL" in t.NOTES["E14"]
    x = got["tỉ lệ lần phát lại 1.000 ảnh bị báo nhầm, Ostrava Phoenix ICON, ngưỡng hiệu chỉnh"]
    assert (x["value"], x["low"], x["high"]) == (0.036, 0.012, 0.072)
    drift_files(tmp_path, window="100.0")                          # đổi cách ghi thì dừng, không âm thầm mất dòng
    with pytest.raises(ValueError):
        rows(tmp_path, "E14")


def bench_rows(batch, **extra):
    return [{"batch": batch, "config": c, "run": k, "seconds": s, "rows_out": 24, **extra} for c in ("A_khong_pipeline", "B_pipeline") for k, s in enumerate((3, 1, 2, 5, 4))]


def test_benchmark_must_be_the_chosen_batch(tmp_path):
    batch = t.BENCH["E19 1×"]
    put(tmp_path, f"work/stats/bench/{batch}.csv", bench_rows(batch, wrong=11))
    got = rows(tmp_path, "E19")
    assert got["thời gian trả lời, có pipeline"]["value"] == 3 and got["câu trả lời sai, không pipeline"]["value"] == 11
    assert not t.few(got["thời gian trả lời, có pipeline"])
    put(tmp_path, f"work/stats/bench/{batch}.csv", bench_rows("đợt khác", wrong=11))
    with pytest.raises(ValueError, match="đợt chạy khác"):
        rows(tmp_path, "E19")


def replay(where, value):
    return {"where": where, "speed": 1000.0, "summary": {"latency_s": {"end_to_end": {"p50": value, "p95": value}}, "images": 10, "predicted_peak_per_min": 5, "missing": 0}}


def test_local_replay_trials_are_not_results(tmp_path):
    put(tmp_path, "work/e13/e13-1000-20260101t000000.json", replay("local", 1))
    put(tmp_path, "work/e13/e13-1000-20260101t000000.manifest.json", [])
    with pytest.raises(t.Missing):
        rows(tmp_path, "E13")
    put(tmp_path, "work/e13/e13-1000-20260102t000000.json", replay("aws", 30))
    got = rows(tmp_path, "E13")["độ trễ cả luồng, 1000×, p50"]
    assert (got["value"], got["runs"], got["place"]) == (30, 1, "AWS")


def test_leakage_without_patient_ids_is_unknown_not_zero(tmp_path):
    names = ("ảnh test có nhóm trong train, trung vị 100 lần chia theo ảnh", "khoảng 95% các lần chia: dưới", "khoảng 95% các lần chia: trên")
    put(tmp_path, "work/stats/health/health.csv", [{"source": s, "group": "ro_ri", "metric": m, "value": v} for s, v in (("a", 0.5), ("b", 0.0)) for m in names])
    put(tmp_path, "work/stats/health/grades.csv", [{"source": "a", "group": "ro_ri", "grade": "nghiêm trọng"}, {"source": "b", "group": "ro_ri", "grade": "chưa đánh giá được"}])
    got = rows(tmp_path, "E15")
    assert got["tỉ lệ ảnh test bị rò rỉ, a"]["value"] == 0.5 and got["tỉ lệ ảnh test bị rò rỉ, b"]["value"] == ""


def test_lock_results_keep_the_failing_variant_apart(tmp_path):
    base = {"lock": "khóa Redis", "write": "ghi có điều kiện", "runs": 10}
    three = [{**base, "what": w, "wrong_runs": 0} for w in ("job", "model", "eps")]
    put(tmp_path, "work/e18/burst.json", [*three, {**base, "what": "fill", "wrong_runs": None}, {**base, "what": "replay", "write": None, "wrong_runs": 5}])
    stall = [{**x, "fault": "treo quá TTL", "checks_seen": True} for x in three]
    put(tmp_path, "work/e18/stall.json", [*stall, {**stall[0], "checks_seen": False, "wrong_runs": 10}])
    got = rows(tmp_path, "E18")
    assert {k: (v["value"], v["sample"]) for k, v in got.items()} == {
        "gọi đồng thời, khóa Redis, ghi có điều kiện: lần sai": (0, "30 lần chạy"),
        "giữ khóa bị treo quá hạn, khóa Redis, ghi có điều kiện: lần sai": (0, "30 lần chạy"),
        "giữ khóa bị treo quá hạn, khóa Redis, ghi có điều kiện, chỉ so fencing token: lần sai": (10, "10 lần chạy")}
    put(tmp_path, "work/e18/burst.json", three[:2])
    with pytest.raises(ValueError, match="thiếu tình huống"):
        rows(tmp_path, "E18")


@pytest.mark.parametrize("change", [{"checks_seen": None}, {"fault": "tên khác"}])
def test_lock_file_with_other_names_stops(tmp_path, change):
    x = [{"what": w, "lock": "khóa Redis", "write": "ghi có điều kiện", "runs": 10, "wrong_runs": 0, "fault": "treo quá TTL", "checks_seen": True} for w in ("job", "model", "eps")]
    put(tmp_path, "work/e18/burst.json", x)
    put(tmp_path, "work/e18/stall.json", x)
    assert len(rows(tmp_path, "E18")) == 2
    put(tmp_path, "work/e18/stall.json", [{k: change.get(k, v) for k, v in y.items() if change.get(k, v) is not None} for y in x])
    with pytest.raises((KeyError, ValueError)):
        rows(tmp_path, "E18")


def test_one_row_or_stop():
    data = [{"a": 1}, {"a": 1}, {"a": 2}]
    assert t.one(data, a=2) == {"a": 2}
    for v in (1, 3):
        with pytest.raises(ValueError):
            t.one(data, a=v)


def test_search_recall_needs_every_unit(tmp_path):
    put(tmp_path, "work/stats/e16/approx.csv", [{"cách": k, "recall@10": 1, "lượt hỏi": 300} for k in ("FAISS HNSW, ứng viên như pipeline", "FAISS IVF, dò 8 cụm") for _ in range(4)])
    with pytest.raises(ValueError, match="phải có 5 đơn vị, đọc được 4"):
        rows(tmp_path, "E16")


def test_a_missing_engine_stops_the_table(tmp_path):
    for scale in ("1×", "10×"):
        batch = t.BENCH[f"E3 {scale}"]
        put(tmp_path, f"work/stats/bench/{batch}.csv", [{"batch": batch, "config": c, "seconds": 1} for c in ("pandas", "duckdb", "spark")])
    with pytest.raises(ValueError, match="E3: phải có 8 dòng, đọc được 6"):
        t.collect(str(tmp_path))


def test_changed_file_stops_the_table(tmp_path):
    put(tmp_path, "work/e8/lambda.json", {"ingest": {}})
    with pytest.raises(KeyError):
        t.collect(str(tmp_path))


def test_files_are_written_together_and_name_what_is_missing(tmp_path, monkeypatch):
    put(tmp_path, "work/e1/1.json", e1_file([800, 900, 1000]))
    monkeypatch.chdir(tmp_path)
    t.main([])
    with open(tmp_path / t.OUT / "ket_qua.csv", encoding="utf-8", newline="") as f:
        got = list(csv.DictReader(f))
    assert {x["exp"] for x in got} == set(t.PARTS) and [x["value"] for x in got if x["exp"] == "E9"] == [""]
    before = (tmp_path / t.OUT / "ket_qua.csv").read_bytes()
    put(tmp_path, "work/e1/1.json", e1_file([800, 900, float("nan")]))
    with pytest.raises(ValueError):
        t.main([])
    assert (tmp_path / t.OUT / "ket_qua.csv").read_bytes() == before


def test_sources_and_too_few_runs_are_shown(tmp_path):
    put(tmp_path, "work/e1/1.json", e1_file([800, 900, 1000]))
    got, missing = t.collect(str(tmp_path))
    text = t.markdown(got, missing)
    assert "3 (chưa đủ 5)" in text and "`work/e1/1.json`" in text and "800 – 1.000 (thấp – cao nhất)" in text
    assert "E1" not in missing and {x["source"] for x in got} == {"work/e1/1.json"}
